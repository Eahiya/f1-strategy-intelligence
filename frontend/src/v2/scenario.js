// A Strategy Lab scenario lives in the URL so it can be shared: what-if sliders (sc, pit), your own plan
// (plan), the simulated race on screen (race) and the head-to-head pair (vs). Anything invalid reads as unset.

const LETTER = { SOFT: 'S', MEDIUM: 'M', HARD: 'H' };
const COMPOUND = { S: 'SOFT', M: 'MEDIUM', H: 'HARD' };
const MAX_STOPS = 4;
export const N_RACES = 2000;
export const SC_RANGE = [0, 3];
export const PIT_RANGE = [5, 60];
const KEYS = ['sc', 'pit', 'plan', 'race', 'vs'];
const WRITABLE = [...KEYS, 'tab'];   // the open tab is written like a scenario key but kept across circuits

/** {compounds, pit_laps} -> "M21-H": each stint's tyre letter, then the lap it ends on (none for the last). */
export function encodePlan({ compounds, pit_laps }) {
  return compounds.map((c, i) => `${LETTER[c]}${i < pit_laps.length ? pit_laps[i] : ''}`).join('-');
}

/** "M21-H" -> {compounds, pit_laps}, or null unless it is a well-formed plan for a race of raceLaps laps. */
export function decodePlan(code, raceLaps) {
  if (typeof code !== 'string' || !code) return null;
  const parts = code.toUpperCase().split('-');
  if (parts.length < 2 || parts.length > MAX_STOPS + 1) return null;
  const compounds = [];
  const pit_laps = [];
  for (const [i, part] of parts.entries()) {
    const m = /^([SMH])(\d*)$/.exec(part);
    if (!m) return null;
    const last = i === parts.length - 1;
    if (last ? m[2] !== '' : m[2] === '') return null;
    compounds.push(COMPOUND[m[1]]);
    if (!last) pit_laps.push(Number(m[2]));
  }
  const ok = pit_laps.every((p, i) => p >= 1 && p < raceLaps && (i === 0 || p > pit_laps[i - 1]));
  return ok ? { compounds, pit_laps } : null;
}

const number = (raw, [lo, hi]) => {
  if (raw === null || raw.trim() === '') return null;
  const v = Number(raw);
  return Number.isFinite(v) && v >= lo && v <= hi ? v : null;
};

/** Read the scenario from URL search params, for a circuit with info.race_laps laps. */
export function readScenario(params, info) {
  const laps = info.race_laps;
  const race = number(params.get('race'), [0, N_RACES - 1]);
  const pair = (params.get('vs') || '').split('~');
  let vs = null;
  if (pair.length === 2) {
    const [a, b] = pair.map((c) => decodePlan(c, laps));
    if (a && b && encodePlan(a) !== encodePlan(b)) vs = [a, b];
  }
  return {
    sc: number(params.get('sc'), SC_RANGE),
    pit: number(params.get('pit'), PIT_RANGE),
    plan: decodePlan(params.get('plan'), laps),
    race: race !== null && Number.isInteger(race) ? race : null,
    vs,
  };
}

/** New search params with the given scenario keys set; null or undefined values remove the key. */
export function writeScenario(params, patch) {
  const next = new URLSearchParams(params);
  for (const key of WRITABLE) {
    if (!(key in patch)) continue;
    const v = patch[key];
    if (v === null || v === undefined) next.delete(key);
    else if (key === 'plan') next.set(key, encodePlan(v));
    else if (key === 'vs') next.set(key, v.map(encodePlan).join('~'));
    else next.set(key, String(v));
  }
  return next;
}

/** Search params with every scenario key removed (for a new circuit or era). */
export const clearScenario = (params) => writeScenario(params, Object.fromEntries(KEYS.map((k) => [k, null])));
