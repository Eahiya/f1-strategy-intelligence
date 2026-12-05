"""Hierarchical Bayesian pooling of per-race tyre estimates (offline fitting only; needs numpyro + jax).

For one parameter in one era, each row of `obs` is a race's estimate y with standard error se for a
(circuit, label) cell whose Pirelli grade (or label, when ungraded or too rare) is `key`:

    y_r        ~ N(theta_r, se_r)
    theta_r    ~ N(mu_cell, sigma_season)                    season-to-season change at a circuit
    mu_cell    =  mu_label + g_key + tau_circuit * u_cell      circuit's own long-run value
    g_key      ~ N(0, tau_grade)   (0 when key == label)      grade effect, shared across labels
    mu_label   ~ N(median_label(y), 10 s + 1e-3)
    tau_*, sigma_season ~ HalfNormal(s)

Grades are crossed with labels (C3 is the hard at one race and the soft at another), so the grade
enters as an additive effect rather than a level nested under the label.

The live API never imports this module.
"""
import zlib
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

import jax

jax.config.update("jax_enable_x64", True)
jax.config.update("jax_platform_name", "cpu")

import jax.numpy as jnp  # noqa: E402
import numpyro  # noqa: E402
import numpyro.distributions as dist  # noqa: E402
from numpyro.diagnostics import split_gelman_rubin  # noqa: E402
from numpyro.infer import MCMC, NUTS  # noqa: E402

RHAT_MAX, DIVERGENCE_MAX = 1.05, 0.01
SE_FLOOR = 1e-4
# NUTS length per chain (2 chains). Tests lower these for speed; fitting uses the defaults.
SETTINGS = {"warmup": 300, "samples": 300}
PAD = 16  # rows, cells and keys are padded to multiples of this so folds reuse one compiled sampler


class HierarchyConvergenceError(RuntimeError):
    pass


@dataclass
class HierFit:
    circuit_mean: Dict[Tuple[str, str], float]
    weight_local: Dict[Tuple[str, str], float]
    group_mean: Dict[str, float]
    draws: Dict[Tuple[str, str], np.ndarray]
    rhat_max: float
    divergence_frac: float
    sigma_season: Tuple[float, float] = (0.0, 0.0)   # posterior mean, sd


def _model(y, se, cell, cell_label, cell_key, key_on, label_loc, s, sig_loc, sig_scale):
    n_cells, n_keys = cell_label.shape[0], key_on.shape[0]
    tau_c = numpyro.sample("tau_circuit", dist.HalfNormal(s))
    tau_g = numpyro.sample("tau_grade", dist.HalfNormal(s))
    # HalfNormal(s) when sig_loc = 0; otherwise a prior carried from an era where it is identified
    sig = numpyro.sample("sigma_season", dist.TruncatedNormal(sig_loc, sig_scale, low=0.0))
    mu_l = numpyro.sample("mu_label", dist.Normal(label_loc, 10 * s + 1e-3))
    g = numpyro.sample("g_raw", dist.Normal(0.0, 1.0).expand([n_keys])) * tau_g * key_on
    u = numpyro.sample("u", dist.Normal(0.0, 1.0).expand([n_cells]))
    mu_cell = numpyro.deterministic("mu_cell", mu_l[cell_label] + g[cell_key] + tau_c * u)
    # theta integrated out: y ~ N(mu_cell, sqrt(sigma_season² + se²))
    numpyro.sample("y", dist.Normal(mu_cell[cell], jnp.sqrt(sig ** 2 + se ** 2)), obs=y)


_SAMPLERS: Dict[tuple, MCMC] = {}


def _sampler(shape: tuple, warmup: int, samples: int, target: float) -> MCMC:
    k = shape + (warmup, samples, target)
    if k not in _SAMPLERS:
        _SAMPLERS[k] = MCMC(NUTS(_model, target_accept_prob=target, dense_mass=True), num_warmup=warmup, num_samples=samples,
                            num_chains=2, chain_method="sequential", progress_bar=False, jit_model_args=True)
    return _SAMPLERS[k]


def _pad(n: int) -> int:
    return max(PAD, -(-n // PAD) * PAD)


def _seed(seed) -> int:
    return zlib.crc32(str(seed).encode()) % 2 ** 31 if not isinstance(seed, int) else seed % 2 ** 31


def fit_hierarchy(obs: pd.DataFrame, seed, n_draws: int = 400, warmup: Optional[int] = None,
                  samples: Optional[int] = None,
                  sigma_prior: Optional[Tuple[float, float]] = None) -> HierFit:
    """sigma_prior: (mean, sd) for the season-to-season spread. Needed when few circuits have more than one
    race, since one race per circuit cannot separate season spread from circuit spread."""
    warmup = warmup or SETTINGS["warmup"]
    samples = samples or SETTINGS["samples"]
    obs = obs.reset_index(drop=True)
    labels = sorted(obs.label.unique())
    cells = sorted({(c, l) for c, l in zip(obs.circuit, obs.label)})
    cell_key = {cl: obs[(obs.circuit == cl[0]) & (obs.label == cl[1])].key.iloc[-1] for cl in cells}
    keys = sorted(set(cell_key.values()))
    li, ci, ki = ({v: i for i, v in enumerate(x)} for x in (labels, cells, keys))

    y = obs.y.to_numpy(float)
    se = np.maximum(obs.se.to_numpy(float), SE_FLOOR)
    within = [np.var(d.y.to_numpy(float)) for _, d in obs.groupby("label") if len(d) > 1]
    s = float(np.sqrt(np.mean(within))) if within and np.mean(within) > 0 else float(np.std(y))
    s = max(s, 1e-3)
    label_loc = np.array([float(np.median(obs[obs.label == l].y)) for l in labels])

    n_r, n_c, n_k, n_l = _pad(len(y)), _pad(len(cells)), _pad(len(keys)), len(labels)
    # Padded rows sit on padded cell slot n_c-1 or beyond the real cells, with a huge se: no information.
    yp = np.zeros(n_r); yp[:len(y)] = y
    sep = np.full(n_r, 1e3); sep[:len(y)] = se
    cell = np.full(n_r, n_c - 1, int); cell[:len(y)] = [ci[(c, l)] for c, l in zip(obs.circuit, obs.label)]
    cl_lab = np.zeros(n_c, int); cl_lab[:len(cells)] = [li[l] for _, l in cells]
    cl_key = np.zeros(n_c, int); cl_key[:len(cells)] = [ki[cell_key[cl]] for cl in cells]
    key_on = np.zeros(n_k); key_on[:len(keys)] = [0.0 if k in li else 1.0 for k in keys]

    args = dict(y=yp, se=sep, cell=cell, cell_label=cl_lab, cell_key=cl_key, key_on=key_on,
                label_loc=label_loc, s=s,
                sig_loc=float(sigma_prior[0]) if sigma_prior else 0.0,
                sig_scale=float(max(sigma_prior[1], 0.25 * sigma_prior[0], 1e-4)) if sigma_prior else s)
    rng_key = jax.random.PRNGKey(_seed(seed))
    # Up to three attempts: as asked, then longer and more careful, then the same from a fresh seed.
    attempts = ((0.9, warmup, samples, rng_key), (0.99, 2 * warmup, 3 * samples, rng_key),
                (0.99, 2 * warmup, 3 * samples, jax.random.fold_in(rng_key, 1)))
    for target, wu, ns, key in attempts:
        mcmc = _sampler((n_r, n_c, n_k, n_l), wu, ns, target)
        mcmc.run(key, extra_fields=("diverging", "num_steps"), **{k: (jnp.asarray(v) if isinstance(v, np.ndarray) else v)
                                                           for k, v in args.items()})
        grouped = mcmc.get_samples(group_by_chain=True)
        div = float(np.mean(np.asarray(mcmc.get_extra_fields()["diverging"])))
        checks = {n: np.asarray(grouped[n]) for n in ("tau_circuit", "tau_grade", "sigma_season", "mu_label")}
        checks["mu_cell"] = np.asarray(grouped["mu_cell"])[..., :len(cells)]
        rhats = {n: float(np.nanmax(split_gelman_rubin(a))) for n, a in checks.items()}
        worst = max(rhats, key=rhats.get)
        rhat = rhats[worst]
        if rhat <= RHAT_MAX and div <= DIVERGENCE_MAX:
            break
    else:
        jax.clear_caches()
        raise HierarchyConvergenceError(f"r-hat {rhat:.3f} ({worst}), divergences {div:.1%} after 3 attempts")

    post = mcmc.get_samples()
    # Each run compiles afresh and JAX never frees the code: without this a long process (the test suite, a
    # backtest worker) leaks ~600 memory mappings per fit and aborts at the kernel's limit.
    jax.clear_caches()
    mu_cell = np.asarray(post["mu_cell"])[:, :len(cells)]
    tau_c = np.asarray(post["tau_circuit"])
    sig = np.asarray(post["sigma_season"])
    u_dev = tau_c[:, None] * np.asarray(post["u"])[:, :len(cells)]
    mu_l = np.asarray(post["mu_label"])
    g = np.asarray(post["g_raw"])[:, :len(keys)] * np.asarray(post["tau_grade"])[:, None] * key_on[:len(keys)]

    rng = np.random.default_rng(_seed(seed))
    n_post = len(tau_c)
    idx = rng.choice(n_post, n_draws, replace=n_draws > n_post)
    z = rng.standard_normal((n_draws, len(cells)))
    theta_new = mu_cell[idx] + sig[idx, None] * z

    prior_var = float(np.mean(tau_c ** 2))
    circuit_mean, weight_local, draws = {}, {}, {}
    for cl, i in ci.items():
        circuit_mean[cl] = float(mu_cell[:, i].mean())
        w = 1.0 - float(np.var(u_dev[:, i])) / prior_var if prior_var > 0 else 0.0
        weight_local[cl] = float(np.clip(w, 0.0, 1.0))
        draws[cl] = theta_new[:, i]

    group_mean = {l: float(mu_l[:, i].mean()) for l, i in li.items()}
    for k, j in ki.items():
        if k in li:
            continue
        members = [cl for cl in cells if cell_key[cl] == k]
        n_rows = np.array([((obs.circuit == c) & (obs.label == l)).sum() for c, l in members], float)
        vals = np.array([float((mu_l[:, li[l]] + g[:, j]).mean()) for _, l in members])
        group_mean[k] = float(np.average(vals, weights=n_rows))
    return HierFit(circuit_mean, weight_local, group_mean, draws, rhat, div, (float(sig.mean()), float(sig.std())))
