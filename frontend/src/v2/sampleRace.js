import { groupMirrors } from './plans';

/** Running totals of a list of lap times. */
export function cumulative(laps) {
  let t = 0;
  return laps.map((x) => (t += x));
}

/** Order of the plans once `lap` laps are done: [{index, time, gap}], leader first, gap in seconds. */
export function standingsAt(plans, lap) {
  const rows = plans.map((p, index) => ({ index, time: p.lap_times.slice(0, lap).reduce((a, b) => a + b, 0) }));
  rows.sort((a, b) => a.time - b.time);
  return rows.map((r) => ({ ...r, gap: Math.round((r.time - rows[0].time) * 1000) / 1000 }));
}

const COUNT = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six'];
const lapsText = (p) => (p.first === p.last ? `${p.first}` : `${p.first}-${p.last}`);

function group(periods, kind, name) {
  const ps = periods.filter((p) => p.kind === kind);
  if (!ps.length) return null;
  const n = COUNT[ps.length] || String(ps.length);
  const word = ps.length === 1 && ps[0].first === ps[0].last ? 'lap' : 'laps';
  return `${n} ${name}${ps.length === 1 ? '' : 's'} (${word} ${ps.map(lapsText).join(' and ')})`;
}

/** One sentence naming the neutralised periods in a simulated race. */
export function describeTrack(periods) {
  const parts = [group(periods, 'SC', 'safety car'), group(periods, 'VSC', 'virtual safety car')].filter(Boolean);
  if (!parts.length) return 'A clean race: no safety car or virtual safety car.';
  const [first, ...rest] = parts;
  return `${first}${rest.length ? ` and ${rest.join(' and ').replace(/^./, (c) => c.toLowerCase())}` : ''}.`;
}

/** The plans worth racing against each other: the best plan and the next two that differ from it
 *  by more than tyre order. */
export function samplePlans(ranked) {
  return [ranked[0], ...groupMirrors(ranked).slice(0, 2)].filter(Boolean);
}

const NEUTRAL = { SC: 'safety car', VSC: 'virtual safety car' };
const sec = (s) => `${Number(s).toFixed(1)} s`;

/** How one pit stop went in a simulated race: where, whether it moved from the plan and why, and its cost. */
export function pitSentence(pit, normalLoss) {
  const cost = pit.under ? `(${sec(pit.loss)}, not ${sec(normalLoss)})` : `(${sec(pit.loss)})`;
  const moved = `lap ${pit.lap} instead of ${pit.planned}`;
  if (pit.reason === 'neutral') return `${moved}, for the ${NEUTRAL[pit.under]} ${cost}`;
  if (pit.reason === 'wear_faster') return `${moved}, tyres wearing faster than planned ${cost}`;
  if (pit.reason === 'wear_slower') return `${moved}, tyres lasting longer than planned ${cost}`;
  if (pit.under) return `lap ${pit.lap}, under the ${NEUTRAL[pit.under]} ${cost}`;
  return `lap ${pit.lap} ${cost}`;
}
