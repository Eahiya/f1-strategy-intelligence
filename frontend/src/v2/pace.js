/** Wording and chart shaping for the Pace page. Gaps are s/lap behind the fastest car (or a teammate). */

export const paceLabel = (gap) => (gap < 0.005 ? 'fastest' : `+${gap.toFixed(2)} s/lap`);

/** A race's pace against the leading car's trend: negative is quicker than that, this once. */
export const signedPace = (v, digits = 2) => {
  const r = Number(v.toFixed(digits));
  return `${r < 0 ? '−' : '+'}${Math.abs(r).toFixed(digits)} s`;
};

/** A teammate pair is named faster-first by the API; it is only "faster" when its 80% band excludes zero. */
export function teammateLine(p) {
  const by = Math.abs(p.gap).toFixed(2);
  if (p.hi >= 0) return `${p.driver} and ${p.teammate} too close to call (${p.driver} by ${by} s/lap)`;
  return `${p.driver} faster than ${p.teammate} by ${by} s/lap`;
}

/** One row per round: team -> trend gap, team_race -> that race's gap (only where the team raced). */
export function chartRows(teams) {
  const rows = new Map();
  teams.forEach((t) => t.rounds.forEach((r) => {
    if (!rows.has(r.round)) rows.set(r.round, { round: r.round, circuit: r.circuit });
    const row = rows.get(r.round);
    row[t.team] = r.trend;
    if (r.measured) row[`${t.team}_race`] = r.gap;
  }));
  return [...rows.values()].sort((a, b) => a.round - b.round);
}

export function forecastLine(c) {
  if (!c || c.model == null) return null;
  const f = (v) => v.toFixed(2);
  const base = `Predicting each race from the races before it, the model is off by ${f(c.model)} s/lap per driver, `
    + `against ${f(c.last_race)} for "same as last race" and ${f(c.season_mean)} for the season average so far `
    + `(${c.races} races).`;
  if (Math.abs(c.model - c.season_mean) < 0.01) {
    return `${base} So the model does about as well as the season average: the round-by-round trend adds little here.`;
  }
  return c.model < Math.min(c.last_race, c.season_mean) ? base
    : `${base} The season average so far does as well or better, so the round-by-round trend adds little here.`;
}

export const leftOutLine = (n) => (n > 0
  ? `${n} race${n === 1 ? '' : 's'} of these regulations ${n === 1 ? 'is' : 'are'} left out: wet, or timing that cannot `
    + 'separate the cars from their tyres.'
  : null);

export function wearLine(w) {
  if (!w || w.gain == null) return null;
  if (!w.kept) {
    return `Do some cars wear their tyres faster? On races held out of the fit, a per-team wear rate predicted `
      + `lap-time change no better than the race's own tyre curve (${w.races} races), so there is no clear `
      + `difference and the Strategy Lab plans for an average car.`;
  }
  const names = Object.entries(w.factors || {}).sort((a, b) => a[1] - b[1]).map(([t, k]) => `${t} ×${k.toFixed(2)}`);
  return `Teams wear their tyres at measurably different rates on held-out races: ${names.join(', ')}.`;
}
