import { cumulative } from './sampleRace';

/** Team colours, close to each team's livery, for the dots on the track map. */
const TEAM_COLOURS = {
  'Red Bull Racing': '#3671C6', Ferrari: '#E8002D', Mercedes: '#27F4D2', McLaren: '#FF8000',
  'Aston Martin': '#229971', Alpine: '#FF87BC', Williams: '#64C4FF', Haas: '#B6BABD', 'Haas F1 Team': '#B6BABD',
  'Kick Sauber': '#52E252', Sauber: '#52E252', Audi: '#C0C7CC', 'Alfa Romeo': '#C92D4B', AlphaTauri: '#5E8FAA',
  RB: '#6692FF', 'Racing Bulls': '#6692FF', Cadillac: '#D4AF37',
};
export const teamColour = (team) => TEAM_COLOURS[team] || '#8a939b';

const sum = (xs) => xs.reduce((a, b) => a + b, 0);

/** The latest moment in the race: when the last car's record ends. */
export const raceEnd = (drivers) => Math.max(...drivers.map((d) => sum(d.lap_times)));

/** Race time to jump to when lap `lap` is chosen: when the winner (first in the list) starts it. The last lap plays
 *  the race out. */
export function seekLap(drivers, lap, raceLaps) {
  if (lap >= raceLaps) return raceEnd(drivers);
  return lap <= 1 ? 0 : cumulative(drivers[0].lap_times)[lap - 2];
}

/** Where a car is t seconds into the race: laps done, how far round the current lap (0-1), and whether it is
 *  stopped in the pit lane. A stop's wait comes at the start of the out-lap, which is where the real lap times
 *  put most of the time a stop costs. */
export function carAt(d, t) {
  const wait = Object.fromEntries((d.pits || []).map((p) => [p.lap + 1, p.wait || 0]));
  let start = 0;
  for (let i = 0; i < d.lap_times.length; i += 1) {
    const lapTime = d.lap_times[i];
    if (t < start + lapTime) {
      const w = Math.min(wait[i + 1] || 0, lapTime * 0.9);
      const into = t - start;
      if (into < w) return { done: i, frac: 0, inPit: true, finished: false };
      return { done: i, frac: (into - w) / (lapTime - w), inPit: false, finished: false };
    }
    start += lapTime;
  }
  return { done: d.lap_times.length, frac: 0, inPit: false, finished: true };
}

/** The lap the leader (first in the list) is on at time t, capped at the race distance. */
export const leaderOn = (drivers, t, raceLaps) => Math.min(raceLaps, carAt(drivers[0], t).done + 1);

/** The tyre a car is on during `lap`. */
export function tyreOn(d, lap) {
  const s = d.stints.find((x) => lap >= x.first && lap <= x.last) || d.stints.at(-1);
  return s ? s.compound : null;
}

/** The order at race time t, as the timing screen shows it: by laps completed, then by when each car crossed the
 *  line last. Each row has the car's index in `drivers`, where it is on the lap (for the map), and its gap to the
 *  leader at that line (null for the leader and on lap 1). A car the leader crossed the line a lap ahead of is
 *  shown laps down instead. A retired car is out, at the bottom. */
export function runningOrder(drivers, t) {
  const rows = drivers.map((d, index) => {
    const pos = carAt(d, t);
    const out = d.retired && pos.finished;
    const done = pos.finished ? d.lap_times.length : pos.done;
    const cum = cumulative(d.lap_times);
    return { index, driver: d.driver, ...pos, out, done, crossed: done ? cum[done - 1] : 0, cum };
  });
  rows.sort((a, b) => (a.out - b.out) || (b.done - a.done) || (a.crossed - b.crossed) || (b.frac - a.frac));
  const lead = rows[0];
  return rows.map((r, i) => {
    let gap = null;
    let lapsDown = 0;
    if (i > 0 && !r.out && r.done > 0) {
      lapsDown = lead.cum.filter((c) => c <= r.crossed).length - r.done;
      if (lapsDown < 1) {
        lapsDown = 0;
        gap = r.crossed - lead.cum[r.done - 1];
      }
    }
    const { cum, crossed, ...rest } = r;   // eslint-disable-line no-unused-vars
    return { ...rest, gap, lapsDown };
  });
}

/** Cars the official result places lower than where they crossed the line: a penalty or a disqualification. */
export function officialChanges(drivers) {
  const fin = drivers.filter((d) => !d.retired && d.finish_pos != null);
  const crossed = [...fin].sort((a, b) => b.lap_times.length - a.lap_times.length || sum(a.lap_times) - sum(b.lap_times));
  const official = [...fin].sort((a, b) => a.finish_pos - b.finish_pos);
  return crossed.map((d, i) => ({ d, crossed: i + 1, rank: official.indexOf(d) + 1 }))
    .filter((x) => x.rank > x.crossed)
    .map((x) => ({ driver: x.d.driver, crossed: x.crossed, official: x.d.finish_pos }));
}
