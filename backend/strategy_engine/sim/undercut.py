"""Two cars, one place: does pitting first (the undercut) or staying out (the overcut) win it?

From the line before `lap`, car A runs gap_s behind car D. Each car runs its tyres to its stop, then a new set,
with lap times from the circuit's tyre model (the same draws for both cars: they race on the same track), its
own pace offset and its own persistent lap noise. Safety cars are not included: this is the green-flag
question. After both stops, whoever leads has the place unless the car behind passes on track: within a
second, it tries each lap with the circuit's passing odds; otherwise it is held up 0.7 s behind.

A measured correction (UndercutCorrection) can be added to the undercut, when the car behind stops first: the
time swing of real undercuts against this model's is a line in the laps until the cover, for what the model
leaves out (the car ahead pushing on its in-lap; the car behind held up in dirty air, its pace hidden until it
is in clean air).
"""
from dataclasses import dataclass

import numpy as np

from strategy_engine.sim.simulator import SimContext, ar1_noise

ATTACK_S = 1.0       # within this, the car behind can try to pass
HELD_S = 0.7         # how close a car that cannot pass sits behind: the median gap of close laps without a pass


@dataclass(frozen=True)
class Car:
    compound: str     # tyres on now
    age: int          # their age on `lap`
    next: str         # tyres fitted at the stop
    pit_lap: int      # the in-lap
    pace: float = 0.0  # s/lap added to this car (negative: quicker)


@dataclass(frozen=True)
class UndercutCorrection:
    """Seconds added to the gap of the car that stops first: at_stop_s + per_lap_s * laps until the cover."""
    at_stop_s: float = 0.0
    per_lap_s: float = 0.0

    @classmethod
    def from_dict(cls, d):
        return cls(float(d.get("at_stop_s", 0.0)), float(d.get("per_lap_s", 0.0))) if d else None


@dataclass(frozen=True)
class Passing:
    """Chance per lap that a car within ATTACK_S passes: logistic in its pace advantage (s/lap) and the gap."""
    intercept: float
    slope: float
    gap: float

    def chance(self, advantage, gap):
        z = self.intercept + self.slope * np.asarray(advantage, float) + self.gap * np.asarray(gap, float)
        z = np.clip(z, -50.0, 50.0)
        return 1.0 / (1.0 + np.exp(-z))


def _lap_times(car: Car, lap: int, R: int, ctx: SimContext, idx: np.ndarray, noise: np.ndarray):
    """(expected, actual) lap times from `lap` to the flag, without base pace and fuel (both cars share them)."""
    t = np.arange(lap, R + 1)
    old = t <= car.pit_lap
    age = np.where(old, car.age + (t - lap), t - car.pit_lap - 1).astype(float)
    out = np.zeros((len(idx), len(t)))
    for comp, on in ((car.compound, old), (car.next, ~old)):
        if not on.any():
            continue
        p = ctx.params[comp]
        if comp in ctx.boot:
            b = ctx.boot[comp][idx % len(ctx.boot[comp])]
            off, b1, b2 = b[:, :1], b[:, 1:2], b[:, 2:3]
        else:
            off, b1, b2 = (np.full((len(idx), 1), float(p[k])) for k in ("offset", "b1", "b2"))
        a = age[on][None, :]
        out[:, on] = off + b1 * a + b2 * np.maximum(0.0, a - float(p["breakpoint"]))
    out[:, (~old) & (age == 1)] += ctx.warmup_s
    out[:, t == car.pit_lap] += ctx.pit_loss_s
    out += car.pace
    return out, out + ctx.resid_sd * noise


def expected_swing(ctx: SimContext, a: Car, d: Car, lap: int) -> float:
    """Noise-free change in A's gap behind D from `lap` to the later car's out-lap (negative: A gains)."""
    R = ctx.race_laps
    idx = np.zeros(1, int)
    z = np.zeros((1, R - lap + 1))
    ea, _ = _lap_times(a, lap, R, ctx, idx, z)
    ed, _ = _lap_times(d, lap, R, ctx, idx, z)
    j = max(a.pit_lap, d.pit_lap) + 1 - lap
    return float(ea[0, :j + 1].sum() - ed[0, :j + 1].sum())


def two_car(ctx: SimContext, a: Car, d: Car, gap_s: float, lap: int, passing: Passing, seed: int = 0,
            correction: "UndercutCorrection | None" = None) -> dict:
    R, n = ctx.race_laps, ctx.n
    last_stop = max(a.pit_lap, d.pit_lap)
    if min(a.pit_lap, d.pit_lap) < lap or last_stop + 1 > R - 1:
        raise ValueError(f"both stops must fall between lap {lap} and lap {R - 2}")
    for comp in {a.compound, a.next, d.compound, d.next}:
        if comp not in ctx.params:
            raise ValueError(f"no {comp.lower()} tyre data at this circuit")
    rng = np.random.default_rng(seed)
    n_boot = max([len(b) for b in ctx.boot.values()] or [1])
    idx = rng.integers(0, n_boot, n)
    noise = [ar1_noise(rng.standard_normal((n, R - lap + 1)), ctx.ar1) for _ in range(2)]
    ea, ta = _lap_times(a, lap, R, ctx, idx, noise[0])
    ed, td = _lap_times(d, lap, R, ctx, idx, noise[1])

    j = last_stop + 1 - lap                       # column of the later car's out-lap
    G = gap_s + ta[:, :j + 1].sum(axis=1) - td[:, :j + 1].sum(axis=1)   # > 0: A behind
    if correction is not None and d.pit_lap > a.pit_lap:
        G = G + correction.at_stop_s + correction.per_lap_s * (d.pit_lap - a.pit_lap)
    ahead_after = G < 0
    margin = -G
    for k in range(j + 1, R - lap + 1):           # racing to the flag
        a_behind = G > 0
        adv = np.where(a_behind, ed[:, k] - ea[:, k], ea[:, k] - ed[:, k])
        passed = (np.abs(G) < ATTACK_S) & (rng.random(n) < passing.chance(adv, np.abs(G)))
        new = G + ta[:, k] - td[:, k]
        G = np.where(a_behind, np.where(passed, -HELD_S, np.maximum(new, HELD_S)),
                     np.where(passed, HELD_S, np.minimum(new, -HELD_S)))
    q = np.percentile(margin, [10, 50, 90])
    return {"ahead_after_stops": round(float(ahead_after.mean()), 4), "ahead_at_flag": round(float((G < 0).mean()), 4),
            "margin_s": {"p10": round(float(q[0]), 2), "p50": round(float(q[1]), 2), "p90": round(float(q[2]), 2)}}
