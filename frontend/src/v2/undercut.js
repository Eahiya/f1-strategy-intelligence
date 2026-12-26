// Pure helpers for the undercut tool in the Strategy Lab.

export const passLine = (needs) => {
  if (needs == null) return null;
  return needs < 0.1 ? 'under 0.1 s/lap quicker' : `${needs.toFixed(1)} s/lap quicker`;
};

export const coverLabel = (kind, laps, lap) => (kind === 'undercut'
  ? `You pit on lap ${lap}, they pit on lap ${lap + laps}`
  : `They pit on lap ${lap}, you pit on lap ${lap + laps}`);

/** How much quicker team `you` is than team `them`, s/lap, from a Team Pace season; null if either is missing. */
export const paceFromTeams = (pace, you, them) => {
  const find = (t) => (pace?.teams || []).find((x) => x.team === t);
  const a = find(you);
  const b = find(them);
  return a && b ? b.gap - a.gap : null;
};

const pct = (x) => `${Math.round(x * 100)}%`;

export const checkLine = (c) => (c && c.n > 0
  ? `Tested on ${c.n} real undercuts in dry races${c.held_out ? ', each predicted with the tyre model and the '
      + `undercut correction refitted without that race and both cars at their pre-race pace where known (${c.with_pace} of them)` : ''}: `
    + `the simulation called ${pct(c.model.accuracy)} of them right, `
    + `against ${pct(c.ahead_keeps.accuracy)} for "the car ahead keeps the place" and ${pct(c.pit_first.accuracy)} `
    + 'for "the car that pits first wins".'
  : null);

// The measured correction to the undercut (see the engine's UndercutCorrection), in plain words.
export const correctionLine = (c) => (c && c.n > 0
  ? `Corrected by ${c.n} real undercuts: the car ahead pushing on its in-lap costs the car behind `
    + `${c.at_stop_s.toFixed(1)} s, and each lap the car ahead waits gives the car behind ${(-c.per_lap_s).toFixed(1)} s `
    + 'back (it had been held up, its pace hidden until it was in clean air).'
  : null);

const car = (c) => ({ compound: c.compound.toUpperCase(), age: Number(c.age), next: c.next.toUpperCase() });

export const undercutBody = (era, circuit, s) => ({
  era, circuit, lap: Number(s.lap), gap_s: Number(s.gap), pace_s: Number(s.pace), you: car(s.you), them: car(s.them),
});
