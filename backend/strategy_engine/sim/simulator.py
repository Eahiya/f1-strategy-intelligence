"""Vectorised Monte Carlo race simulator with common random numbers."""
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

import numpy as np


@dataclass(frozen=True)
class Strategy:
    compounds: Tuple[str, ...]
    pit_laps: Tuple[int, ...]

    @property
    def stops(self) -> int:
        return len(self.pit_laps)

    def stints(self, race_laps: int):
        """[(compound, first_lap, last_lap)]"""
        bounds = (0,) + tuple(self.pit_laps) + (race_laps,)
        return [(c, bounds[i] + 1, bounds[i + 1]) for i, c in enumerate(self.compounds)]

    def label(self) -> str:
        return "-".join(c[0] for c in self.compounds)


@dataclass
class SimContext:
    era: str
    circuit: str
    race_laps: int
    n: int
    seed: int
    sc_per_race: float
    pit_loss_s: float
    pit_loss_sc_s: float
    vsc_per_race: float
    sc_mean_laps: float
    vsc_mean_laps: float
    base_lap: float
    fuel: float
    resid_sd: float
    sc_factor: float
    vsc_factor: float
    warmup_s: float = 0.0
    management: float = 0.0     # m: wear scales by wear_multiplier(planned stint length, m)
    ar1: float = 0.0            # phi: lap-to-lap persistence of the noise
    params: Dict[str, dict] = field(default_factory=dict)        # label -> DegParams used when no bootstrap
    boot: Dict[str, np.ndarray] = field(default_factory=dict)    # label -> (n_boot, 3)


@dataclass
class Scenarios:
    param_idx: np.ndarray   # (n,)
    noise: np.ndarray       # (n, race_laps) unit-variance AR(1) paths
    sc: np.ndarray          # (n, race_laps) bool
    vsc: np.ndarray         # (n, race_laps) bool


@dataclass
class SimResult:
    total: np.ndarray
    lap_mean: np.ndarray


WEAR_CLIP = (0.5, 1.5)


def wear_multiplier(stint_len, m: float) -> np.ndarray:
    """Tyre management: wear rate scales by exp(-m (L - 20) / 10) for a stint planned to last L laps,
    clipped so extreme plans stay within the range the data supports."""
    L = np.asarray(stint_len, float)
    return np.clip(np.exp(-m * (L - 20.0) / 10.0), *WEAR_CLIP)


def ar1_noise(z: np.ndarray, phi: float) -> np.ndarray:
    """AR(1) paths along axis 1 with unit marginal variance: e_t = phi e_(t-1) + sqrt(1 - phi²) z_t."""
    if phi == 0:
        return z
    e = np.empty_like(z)
    e[:, 0] = z[:, 0]
    k = np.sqrt(1.0 - phi * phi)
    for t in range(1, z.shape[1]):
        e[:, t] = phi * e[:, t - 1] + k * z[:, t]
    return e


def pool_key(model: dict, facts_c: dict, era: str, circuit: str, label: str) -> str:
    """The key of the parameters compound_params resolves: the circuit's own pool key, else the era
    grade pool when the era has one, else the label pool."""
    local = model["circuits"].get(era, {}).get(circuit, {})
    if label in local:
        return local[label].get("key", label)
    grade = (facts_c.get("allocation") or {}).get(label)
    return grade if grade and grade in model["global"][era] else label


def compound_params(model: dict, facts_c: dict, era: str, circuit: str, label: str) -> Optional[dict]:
    """Circuit params for a compound, falling back to the era-global params for its grade, then label.
    None when the era has no data for the compound at all."""
    local = model["circuits"].get(era, {}).get(circuit, {})
    if label in local:
        return local[label]
    glob = model["global"][era]
    grade = (facts_c.get("allocation") or {}).get(label)
    if grade and grade in glob:
        return glob[grade]
    return glob.get(label)


def make_context(model: dict, facts: dict, era: str, circuit: str, n: int = 2000, seed: int = 0,
                 sc_override: Optional[float] = None, pit_loss_override: Optional[float] = None) -> SimContext:
    fc = facts[era][circuit]
    pit_loss = fc["pit_loss_s"] if pit_loss_override is None else float(pit_loss_override)
    sc_ratio = fc["pit_loss_sc_s"] / fc["pit_loss_s"] if fc["pit_loss_s"] else 0.5
    ctx = SimContext(
        era=era, circuit=circuit, race_laps=int(fc["race_laps"]), n=n, seed=seed,
        sc_per_race=fc["sc_per_race"] if sc_override is None else float(sc_override),
        pit_loss_s=pit_loss, pit_loss_sc_s=pit_loss * sc_ratio,
        vsc_per_race=fc["vsc_per_race"], sc_mean_laps=fc["sc_mean_laps"], vsc_mean_laps=fc["vsc_mean_laps"],
        base_lap=model["base_lap"][era][circuit], fuel=model["fuel_s_per_lap"][era],
        resid_sd=model["residual_sd"][era].get(circuit, 0.0),
        sc_factor=model["sc_lap_factor"], vsc_factor=model["vsc_lap_factor"],
        warmup_s=model.get("warmup_s", {}).get(era, 0.0),
        management=float(model.get("management", {}).get(era, {}).get("m", 0.0)),
        ar1=float(model.get("noise_ar1", {}).get(era, 0.0)))
    for label in ("SOFT", "MEDIUM", "HARD"):
        p = compound_params(model, fc, era, circuit, label)
        if p is None:
            continue
        ctx.params[label] = p
        boot = model["bootstrap"].get(era, {}).get(circuit, {}).get(label)
        if boot:
            ctx.boot[label] = np.asarray(boot, float)
    return ctx


def _windows(rng, n, race_laps, rate, length):
    mask = np.zeros((n, race_laps), bool)
    if rate <= 0 or race_laps < 6:
        return mask
    counts = rng.poisson(rate, n)
    length = max(1, int(round(length)))
    for i in np.nonzero(counts)[0]:
        for start in rng.integers(2, race_laps - 2, counts[i]):
            mask[i, start - 1:min(race_laps, start - 1 + length)] = True
    return mask


def draw_scenarios(ctx: SimContext, model: dict) -> Scenarios:
    rng = np.random.default_rng(ctx.seed)
    n_boot = max([len(b) for b in ctx.boot.values()] or [1])
    sc = _windows(rng, ctx.n, ctx.race_laps, ctx.sc_per_race, ctx.sc_mean_laps)
    vsc = _windows(rng, ctx.n, ctx.race_laps, ctx.vsc_per_race, ctx.vsc_mean_laps) & ~sc
    return Scenarios(param_idx=rng.integers(0, n_boot, ctx.n),
                     noise=ar1_noise(rng.standard_normal((ctx.n, ctx.race_laps)), ctx.ar1), sc=sc, vsc=vsc)


def simulate(strategy: Strategy, ctx: SimContext, model: dict, sc: Scenarios) -> SimResult:
    R = ctx.race_laps
    laps = np.arange(1, R + 1)
    times = np.empty((ctx.n, R))
    for comp, first, last in strategy.stints(R):
        cols = slice(first - 1, last)
        age = (laps[cols] - first).astype(float)
        p = ctx.params[comp]
        hinge = np.maximum(0.0, age - p["breakpoint"])
        if comp in ctx.boot:
            b = ctx.boot[comp][sc.param_idx % len(ctx.boot[comp])]        # (n, 3)
            off, b1, b2 = b[:, :1], b[:, 1:2], b[:, 2:3]
        else:
            off, b1, b2 = p["offset"], p["b1"], p["b2"]
        times[:, cols] = off + (b1 * age + b2 * hinge) * wear_multiplier(last - first + 1, ctx.management)
        if first < R:
            times[:, first] += ctx.warmup_s  # first flying lap of the stint (0-based index = lap first+1)
    times += ctx.base_lap + ctx.fuel * (R - laps) + ctx.resid_sd * sc.noise
    times = np.where(sc.sc, times * ctx.sc_factor, np.where(sc.vsc, times * ctx.vsc_factor, times))
    total = times.sum(axis=1)
    for p in strategy.pit_laps:
        under = sc.sc[:, p - 1] | sc.vsc[:, p - 1]
        total += np.where(under, ctx.pit_loss_sc_s, ctx.pit_loss_s)
    return SimResult(total=total, lap_mean=times.mean(axis=0))
