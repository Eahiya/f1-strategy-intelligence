import { decodePlan, encodePlan, readScenario, writeScenario } from './scenario';

const info = { race_laps: 57 };
const params = (s) => new URLSearchParams(s);

test('a plan encodes as tyre letter and pit lap per stint', () => {
  expect(encodePlan({ compounds: ['MEDIUM', 'HARD'], pit_laps: [21] })).toBe('M21-H');
  expect(encodePlan({ compounds: ['SOFT', 'MEDIUM', 'HARD'], pit_laps: [15, 35] })).toBe('S15-M35-H');
});

test('decoding gives the plan back', () => {
  expect(decodePlan('S15-M35-H', 57)).toEqual({ compounds: ['SOFT', 'MEDIUM', 'HARD'], pit_laps: [15, 35] });
  expect(decodePlan('m21-h', 57)).toEqual({ compounds: ['MEDIUM', 'HARD'], pit_laps: [21] });
});

test.each([
  ['', 'empty'], ['M', 'one stint'], ['M21-H21', 'last stint has a lap'], ['M21-X', 'unknown tyre'],
  ['M30-H20-S', 'laps not increasing'], ['M60-H', 'pit after the flag'], ['M0-H', 'lap zero'],
  ['M57-H', 'pit on the last lap'], ['M5-H10-S15-M20-H25-S', 'too many stops'], ['M2.5-H', 'not a whole lap'],
])('%s is not a plan (%s)', (code) => {
  expect(decodePlan(code, 57)).toBeNull();
});

test('a full link restores every setting', () => {
  const s = readScenario(params('sc=2.5&pit=24&plan=M21-H&race=126&vs=M21-H~M18-H40-M'), info);
  expect(s).toEqual({
    sc: 2.5, pit: 24, plan: { compounds: ['MEDIUM', 'HARD'], pit_laps: [21] }, race: 126,
    vs: [{ compounds: ['MEDIUM', 'HARD'], pit_laps: [21] }, { compounds: ['MEDIUM', 'HARD', 'MEDIUM'], pit_laps: [18, 40] }],
  });
});

test('missing or broken values fall back to defaults instead of failing', () => {
  const empty = { sc: null, pit: null, plan: null, race: null, vs: null };
  expect(readScenario(params(''), info)).toEqual(empty);
  expect(readScenario(params('sc=9&pit=2&plan=M90-H&race=2000&vs=M21-H'), info)).toEqual(empty);
  expect(readScenario(params('sc=abc&pit=&race=-1&vs=M21-H~M21-H'), info)).toEqual(empty);
  expect(readScenario(params('race=12.5'), info).race).toBeNull();
});

test('writing a scenario sets and clears only the named keys', () => {
  const next = writeScenario(params('era=2026&circuit=miami&sc=1'),
    { sc: null, pit: 24.5, plan: { compounds: ['MEDIUM', 'HARD'], pit_laps: [21] }, race: 0 });
  expect(next.get('era')).toBe('2026');
  expect(next.get('circuit')).toBe('miami');
  expect(next.has('sc')).toBe(false);
  expect(next.get('pit')).toBe('24.5');
  expect(next.get('plan')).toBe('M21-H');
  expect(next.get('race')).toBe('0');
  const vs = writeScenario(next, { vs: [{ compounds: ['MEDIUM', 'HARD'], pit_laps: [21] },
                                         { compounds: ['SOFT', 'HARD'], pit_laps: [12] }] });
  expect(vs.get('vs')).toBe('M21-H~S12-H');
  expect(writeScenario(vs, { vs: null }).has('vs')).toBe(false);
});

test('a written scenario reads back the same', () => {
  const s = { sc: 0, pit: 60, plan: { compounds: ['HARD', 'MEDIUM'], pit_laps: [30] }, race: 1999,
              vs: [{ compounds: ['HARD', 'MEDIUM'], pit_laps: [30] }, { compounds: ['MEDIUM', 'HARD'], pit_laps: [20] }] };
  expect(readScenario(writeScenario(params(''), s), info)).toEqual(s);
});
