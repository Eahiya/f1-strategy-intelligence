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
    pit_loss_sc_s: float            # a stop on the lap a safety car comes out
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
    min_stint: int = 1
    max_stint: Dict[str, int] = field(default_factory=dict)      # label -> longest stint seen
    params: Dict[str, dict] = field(default_factory=dict)        # label -> DegParams used when no bootstrap
    boot: Dict[str, np.ndarray] = field(default_factory=dict)    # label -> (n_boot, 3)
    start_s: Dict[str, float] = field(default_factory=dict)      # label -> lap-1 cost of starting on it
    pit_loss_sc_later_s: Optional[float] = None    # later in a safety-car period (default: pit_loss_sc_s)
    pit_loss_vsc_s: Optional[float] = None         # on the lap a VSC begins (default: pit_loss_sc_s)
    pit_loss_vsc_later_s: Optional[float] = None   # later in a VSC (default: pit_loss_vsc_s)

    def __post_init__(self):
        if self.pit_loss_sc_later_s is None:
            self.pit_loss_sc_later_s = self.pit_loss_sc_s
        if self.pit_loss_vsc_s is None:
            self.pit_loss_vsc_s = self.pit_loss_sc_s
        if self.pit_loss_vsc_later_s is None:
            self.pit_loss_vsc_later_s = self.pit_loss_vsc_s

    def stop_losses(self, sc: np.ndarray, vsc: np.ndarray, pit_laps: np.ndarray) -> np.ndarray:
        """What each stop costs: green, or under a safety car or VSC, cheaper once the field has slowed (the lap
        before the in-lap was already neutralised). sc, vsc: (n, race_laps) bool; pit_laps: (n, stops), 1-based."""
        i = pit_laps - 1
        on = lambda a, j: np.take_along_axis(a, np.clip(j, 0, a.shape[1] - 1), axis=1) & (j >= 0)
        s_now, v_now = on(sc, i), on(vsc, i)
        later_s, later_v = s_now & on(sc, i - 1), v_now & on(vsc, i - 1)
        return np.select([later_s, s_now, later_v, v_now],
                         [self.pit_loss_sc_later_s, self.pit_loss_sc_s, self.pit_loss_vsc_later_s, self.pit_loss_vsc_s],
                         self.pit_loss_s)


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
    pit_laps: np.ndarray = None   # (n, stops) the laps each race actually stopped on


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
    # Neutralised stops keep their measured share of a green stop when the green loss is overridden.
    ratio = lambda k, default: (fc.get(k, default) / fc["pit_loss_s"]) if fc["pit_loss_s"] else 0.5
    sc_ratio = ratio("pit_loss_sc_s", None)
    sc_later = ratio("pit_loss_sc_later_s", fc["pit_loss_sc_s"])
    vsc = ratio("pit_loss_vsc_s", fc["pit_loss_sc_s"])
    vsc_later = ratio("pit_loss_vsc_later_s", fc.get("pit_loss_vsc_s", fc["pit_loss_sc_s"]))
    ctx = SimContext(
        era=era, circuit=circuit, race_laps=int(fc["race_laps"]), n=n, seed=seed,
        sc_per_race=fc["sc_per_race"] if sc_override is None else float(sc_override),
        pit_loss_s=pit_loss, pit_loss_sc_s=pit_loss * sc_ratio, pit_loss_sc_later_s=pit_loss * sc_later,
        pit_loss_vsc_s=pit_loss * vsc, pit_loss_vsc_later_s=pit_loss * vsc_later,
        vsc_per_race=fc["vsc_per_race"], sc_mean_laps=fc["sc_mean_laps"], vsc_mean_laps=fc["vsc_mean_laps"],
        base_lap=model["base_lap"][era][circuit], fuel=model["fuel_s_per_lap"][era],
        resid_sd=model["residual_sd"][era].get(circuit, 0.0),
        sc_factor=model["sc_lap_factor"], vsc_factor=model["vsc_lap_factor"],
        warmup_s=model.get("warmup_s", {}).get(era, 0.0),
        management=float(model.get("management", {}).get(era, {}).get("m", 0.0)),
        ar1=float(model.get("noise_ar1", {}).get(era, 0.0)),
        min_stint=int(fc.get("min_stint", 1)), max_stint=dict(fc.get("max_stint", {})),
        start_s={k: float(v) for k, v in model.get("start_s", {}).get(era, {}).items()})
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


# How far a plan may move a stop when it reacts, as a share of the planned stint.
REACT_FRAC = 0.3


def _wear_loss(b1, b2, bp, L):
    """Time lost to wear over a stint of L laps (ages 0..L-1), before and after the cliff."""
    k = np.maximum(0.0, L - 1.0 - bp)
    return b1 * L * (L - 1.0) / 2.0 + b2 * k * (k + 1.0) / 2.0


def _draws(strategy: Strategy, ctx: SimContext, sc: Scenarios):
    """Per-race (offset, b1, b2) arrays and the breakpoint for each compound in the plan."""
    out = {}
    for comp in set(strategy.compounds):
        p = ctx.params[comp]
        if comp in ctx.boot:
            b = ctx.boot[comp][sc.param_idx % len(ctx.boot[comp])]
            out[comp] = (b[:, 0], b[:, 1], b[:, 2], float(p["breakpoint"]))
        else:
            full = np.full(ctx.n, 1.0)
            out[comp] = (p["offset"] * full, p["b1"] * full, p["b2"] * full, float(p["breakpoint"]))
    return out


def _react(strategy: Strategy, ctx: SimContext, sc: Scenarios, draws) -> np.ndarray:
    """The laps each race actually stops on, (n, stops).

    A team watches its tyres. When this race's tyres wear faster than the plan assumed, it stops sooner;
    when they hold up, it stays out longer: each stint is cut or stretched to lose the same time to wear as
    planned, by at most REACT_FRAC of its length. A safety car or virtual safety car in the laps just before a
    stop (within REACT_FRAC of the stint) brings the stop forward to it, for the cheaper stop. Stints stay
    within min_stint and the longest stint seen for each compound. Later stints keep their planned lengths."""
    R, n = ctx.race_laps, ctx.n
    comps, planned = strategy.compounds, strategy.pit_laps
    lengths = np.diff((0,) + tuple(planned))
    neutral = sc.sc | sc.vsc
    out = np.empty((n, len(planned)), int)
    start = np.ones(n, int)                                        # first lap of the current stint
    for s, L in enumerate(lengths):
        comp = comps[s]
        p = ctx.params[comp]
        _, b1, b2, bp = draws[comp]
        lo = max(ctx.min_stint, int(np.ceil((1 - REACT_FRAC) * L)))
        hi = min(ctx.max_stint.get(comp, R), int(np.floor((1 + REACT_FRAC) * L)))
        hi = max(hi, lo)
        target = _wear_loss(p["b1"], p["b2"], bp, float(L))
        cand = np.arange(lo, hi + 1, dtype=float)                   # candidate stint lengths
        loss = _wear_loss(b1[:, None], b2[:, None], bp, cand[None, :])
        fits = loss <= target + 1e-9
        longest = np.where(fits.any(axis=1), lo + (fits.shape[1] - 1 - np.argmax(fits[:, ::-1], axis=1)), lo)
        same = np.abs(_wear_loss(b1, b2, bp, float(L)) - target) <= 1e-9
        length = np.where(same, L, longest)
        pit = start + length - 1
        # a safety car shortly before the stop: come in under it
        for i in np.nonzero(neutral.any(axis=1))[0]:
            w0 = max(start[i] + lo - 1, pit[i] - int(np.ceil(REACT_FRAC * length[i])))
            hits = np.nonzero(neutral[i, w0 - 1:pit[i] - 1])[0]
            if len(hits):
                pit[i] = w0 + hits[0]
        # what is left must still be raceable
        stops_left = len(lengths) - s - 1
        last = comps[-1]
        if stops_left == 0:
            pit = np.clip(pit, R - ctx.max_stint.get(last, R), R - ctx.min_stint)
        else:
            later = int(sum(lengths[s + 1:]))
            pit = np.minimum(pit, R - later - ctx.min_stint)
        pit = np.clip(pit, start + ctx.min_stint - 1, R - 1)
        out[:, s] = pit
        start = pit + 1
    return out


def simulate(strategy: Strategy, ctx: SimContext, model: dict, sc: Scenarios, react: bool = True) -> SimResult:
    """Race times for a plan over every simulated race. With react (the default) the plan moves its stops
    to the tyres and safety cars of each race, as a team would; react=False keeps the stops fixed, for
    replaying strategies that were actually run."""
    times, P, lap_mean = _lap_times(strategy, ctx, sc, react)
    return SimResult(total=times.sum(axis=1), lap_mean=lap_mean, pit_laps=P)


def lap_times(strategy: Strategy, ctx: SimContext, sc: Scenarios, react: bool = True):
    """(times, pit_laps): each simulated race's lap times (n, race_laps) in free air, each stop's loss on its
    in-lap, and the laps it stopped on (n, stops)."""
    times, P, _ = _lap_times(strategy, ctx, sc, react)
    return times, P


def _lap_times(strategy: Strategy, ctx: SimContext, sc: Scenarios, react: bool):
    R, n = ctx.race_laps, ctx.n
    laps = np.arange(1, R + 1)
    draws = _draws(strategy, ctx, sc)
    if strategy.stops and react:
        P = _react(strategy, ctx, sc, draws)
    else:
        P = np.tile(np.asarray(strategy.pit_laps, int), (n, 1))
    bounds = np.concatenate([np.zeros((n, 1), int), P, np.full((n, 1), R)], axis=1)   # (n, stints + 1)
    idx = (laps[None, None, :] > P[:, :, None]).sum(axis=1) if strategy.stops else np.zeros((n, R), int)
    first = np.take_along_axis(bounds, idx, axis=1) + 1
    length = np.take_along_axis(bounds, idx + 1, axis=1) - first + 1
    age = (laps[None, :] - first).astype(float)
    stack = lambda j: np.stack([draws[c][j] for c in strategy.compounds], axis=1)           # (n, stints)
    off, b1, b2 = (np.take_along_axis(stack(j), idx, axis=1) for j in range(3))
    bp = np.asarray([draws[c][3] for c in strategy.compounds])[idx]
    hinge = np.maximum(0.0, age - bp)
    times = off + (b1 * age + b2 * hinge) * wear_multiplier(length, ctx.management)
    times += np.where(age == 1, ctx.warmup_s, 0.0)                  # first flying lap of each stint
    times[:, 0] += ctx.start_s.get(strategy.compounds[0], 0.0)        # cold tyres off the line
    times += ctx.base_lap + ctx.fuel * (R - laps) + ctx.resid_sd * sc.noise
    times = np.where(sc.sc, times * ctx.sc_factor, np.where(sc.vsc, times * ctx.vsc_factor, times))
    lap_mean = times.mean(axis=0)
    if strategy.stops:
        loss = ctx.stop_losses(sc.sc, sc.vsc, P)
        np.add.at(times, (np.repeat(np.arange(n), P.shape[1]), (P - 1).ravel()), loss.ravel())
    return times, P, lap_mean
