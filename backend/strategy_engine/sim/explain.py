"""Explanation text built only from computed quantities."""

TIE_S = 0.5  # plans closer than this on average are reported as a tie
NAMES = {"SOFT": "soft", "MEDIUM": "medium", "HARD": "hard"}


def _deg_loss(p: dict, n: int) -> float:
    return sum(p["b1"] * a + p["b2"] * max(0, a - p["breakpoint"]) for a in range(n))


def is_mirror(a: dict, b: dict) -> bool:
    """True when b runs a's tyres in the reverse order (S-M against M-S)."""
    return a["compounds"] != b["compounds"] and a["compounds"] == b["compounds"][::-1]


def explanation_facts(result: dict) -> dict:
    ranked, inputs = result["ranked"], result["inputs"]
    best = ranked[0]
    stints = list(zip(best["compounds"], [0] + best["pit_laps"], best["pit_laps"] + [result["race_laps"]]))
    comp, a, b = max(stints, key=lambda x: x[2] - x[1])
    p = inputs["deg"][comp]
    facts = {"best_stops": best["stops"], "best_label": best["label"], "longest_compound": comp,
             "stint_laps": b - a, "deg_loss": round(_deg_loss(p, b - a), 3), "b1": p["b1"],
             "b2": p["b2"], "breakpoint": p["breakpoint"], "pit_loss": inputs["pit_loss_s"], "pit_loss_sc": inputs["pit_loss_sc_s"],
             "pit_loss_sc_later": inputs.get("pit_loss_sc_later_s"),
             "sc_per_race": inputs["sc_per_race"], "sc_measured": inputs.get("sc_measured", True), "tie_s": TIE_S}
    if len(ranked) > 1:
        facts["gap_next"] = ranked[1]["gap_to_best"]
        facts["win_prob"] = best["win_prob_vs_next"]
        facts["next_label"], facts["next_stops"] = ranked[1]["label"], ranked[1]["stops"]
        facts["mirror"] = is_mirror(best, ranked[1])
    alt = next((r for r in ranked if r["stops"] != best["stops"]), None)
    if alt:
        facts["alt_stops"], facts["alt_label"], facts["alt_gap"] = alt["stops"], alt["label"], alt["gap_to_best"]
    return facts


def explain(result: dict) -> str:
    f = result["explanation_facts"]
    parts = [f"{f['best_stops']}-stop {f['best_label']} is the fastest plan"]
    if "gap_next" in f and f["gap_next"] < TIE_S and f.get("mirror"):
        parts[0] += (f", in either order: {f['next_label']} uses the same tyres the other way round and is under "
                     f"{TIE_S:.1f} s slower on average.")
    elif "gap_next" in f and f["gap_next"] < TIE_S:
        parts[0] += (f", but {f['next_stops']}-stop {f['next_label']} is too close to separate "
                     f"(under {TIE_S:.1f} s apart on average).")
    elif "gap_next" in f:
        parts[0] += (f": {f['gap_next']:.1f} s ahead of the next-best plan on average, and quicker in "
                     f"{f['win_prob']:.0%} of simulations.")
    else:
        parts[0] += "."
    if "alt_stops" in f:
        parts.append(f"The best {f['alt_stops']}-stop plan ({f['alt_label']}) is {f['alt_gap']:.1f} s slower.")
    if not f.get("sc_measured", True):
        sc = (f"the simulation uses {f['sc_per_race']:.1f} safety cars per race (your setting)"
              if f["sc_per_race"] >= 0.05 else "the simulation has no safety cars assumed (your setting)")
    elif f["sc_per_race"] >= 0.05:
        sc = f"this circuit averages {f['sc_per_race']:.1f} safety cars per race"
    else:
        sc = "the races measured here had no safety cars"
    later = f.get("pit_loss_sc_later")
    if later is not None and abs(later - f["pit_loss_sc"]) >= 0.05:
        under = f"{f['pit_loss_sc']:.1f} s as a safety car comes out and {later:.1f} s once the field is behind it"
    else:
        under = f"or {f['pit_loss_sc']:.1f} s under a safety car"
    parts.append(f"A pit stop costs {f['pit_loss']:.1f} s here, {under}, and {sc}.")
    if f["b1"] <= 0:
        wear = f"it hardly wears for the first {f['breakpoint']:.0f} laps, then slows each lap"
    elif not f.get("b2"):
        wear = f"{f['b1']:.3f} s per lap, steadily"
    elif f.get("b2", 0) < 0:
        wear = f"{f['b1']:.3f} s per lap, levelling off after {f['breakpoint']:.0f} laps of use"
    else:
        wear = f"{f['b1']:.3f} s per lap, rising faster after {f['breakpoint']:.0f} laps of use"
    parts.append(f"On {NAMES[f['longest_compound']]} tyres the longest stint ({f['stint_laps']:.0f} laps) loses "
                 f"{f['deg_loss']:.1f} s to wear ({wear}).")
    return " ".join(parts)
