// Wording for the head-to-head comparison. Margins are B minus A in seconds: positive means A was faster.
import { encodePlan } from './scenario';
import { formatPct, planName } from './theme';

const count = (n) => n.toLocaleString('en-GB');

/** "4.1 s ahead", "2.1 s behind" or "level", from plan A's point of view. */
export function describeMargin(m) {
  if (Math.abs(m) < 0.05) return 'level';
  return `${Math.abs(m).toFixed(1)} s ${m > 0 ? 'ahead' : 'behind'}`;
}

/** How plan A does with and without a safety car or VSC. */
export function describeSplit({ neutralised, green }) {
  if (!neutralised.races) return 'None of these races had a safety car or VSC; try the What if slider to add some.';
  if (!green.races) return 'Every one of these races had a safety car or VSC.';
  return `With a safety car or VSC it finishes ahead in ${formatPct(neutralised.a_ahead)} of ${count(neutralised.races)} `
    + `races; without one, in ${formatPct(green.a_ahead)} of ${count(green.races)}.`;
}

const list = (xs) => (xs.length === 1 ? `${xs[0]}` : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`);

/** A plan as a select option: its URL code and a readable name with its pit laps. */
export function planOption(plan) {
  const stops = plan.stops ?? plan.pit_laps.length;
  return {
    code: encodePlan(plan),
    text: `${planName({ ...plan, stops })}, pit lap${plan.pit_laps.length > 1 ? 's' : ''} ${list(plan.pit_laps)}`,
  };
}
