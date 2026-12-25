import { carAt, officialChanges, raceEnd, runningOrder, seekLap, teamColour, tyreOn } from './realRace';

const car = (driver, lap_times, extra = {}) => ({ driver, team: 'Ferrari', lap_times, pits: [], stints: [], retired: false, ...extra });

describe('runningOrder', () => {
  const a = car('AAA', [90, 90, 90]);
  const b = car('BBB', [91, 91, 91]);

  test('orders cars by distance covered, with the timing gap at the last line crossed', () => {
    const rows = runningOrder([b, a], 200);                       // both on lap 3
    expect(rows.map((r) => r.driver)).toEqual(['AAA', 'BBB']);
    expect(rows[0].gap).toBe(null);
    expect(rows[1].gap).toBeCloseTo(2);
  });

  test('a car still on lap 1 has no gap yet', () => {
    expect(runningOrder([a, b], 45).map((r) => r.gap)).toEqual([null, null]);
  });

  test('a car is laps down once the leader crossed the line a lap ahead of it', () => {
    const lead = car('AAA', [90, 90, 90, 90, 90]);
    const slow = car('SSS', [150, 150]);
    expect(runningOrder([lead, slow], 320)[1]).toMatchObject({ driver: 'SSS', lapsDown: 1, gap: null });
    expect(runningOrder([lead, slow], 200)[1]).toMatchObject({ lapsDown: 0, gap: 60 });  // not yet: 150 against 90
  });

  test('a car waiting in the pit lane keeps its place until it crosses the line', () => {
    const pitting = car('PIT', [90, 130, 90], { pits: [{ lap: 1, wait: 40 }] });   // stops at the start of lap 2
    const rows = runningOrder([pitting, b], 120);
    expect(rows.map((r) => r.driver)).toEqual(['PIT', 'BBB']);    // both have done 1 lap; PIT crossed first
    expect(rows[0].inPit).toBe(true);
    expect(runningOrder([pitting, b], 215).map((r) => r.driver)).toEqual(['BBB', 'PIT']);
  });

  test('a retired car drops to the bottom once its record ends', () => {
    const out = car('OUT', [89], { retired: true });
    const rows = runningOrder([out, a, b], 100);
    expect(rows.map((r) => r.driver)).toEqual(['AAA', 'BBB', 'OUT']);
    expect(rows[2].out).toBe(true);
  });

  test('cars that have taken the flag are ordered by when they crossed it', () => {
    const rows = runningOrder([b, a], 1000);
    expect(rows.map((r) => [r.driver, r.finished])).toEqual([['AAA', true], ['BBB', true]]);
    expect(rows[1].gap).toBeCloseTo(3);
  });
});

test('carAt waits in the pit lane at the start of the out-lap, then laps at the remaining pace', () => {
  const d = car('AAA', [90, 130, 90], { pits: [{ lap: 1, wait: 40 }] });
  expect(carAt(d, 45)).toMatchObject({ done: 0, inPit: false, frac: 0.5 });
  expect(carAt(d, 100)).toMatchObject({ done: 1, inPit: true });
  expect(carAt(d, 175)).toMatchObject({ done: 1, inPit: false, frac: 0.5 });
  expect(carAt(d, 400)).toMatchObject({ done: 3, finished: true });
});

test('seekLap goes to the moment the winner starts that lap, and the last lap plays to the end', () => {
  const drivers = [car('AAA', [90, 90, 90]), car('BBB', [91, 91, 91]), car('OUT', [95], { retired: true })];
  expect(seekLap(drivers, 1, 3)).toBe(0);
  expect(seekLap(drivers, 2, 3)).toBe(90);
  expect(seekLap(drivers, 3, 3)).toBe(raceEnd(drivers));
  expect(raceEnd(drivers)).toBe(273);
});

test('tyreOn gives the compound for the lap a car is on', () => {
  const d = car('AAA', [1, 1, 1, 1], { stints: [{ compound: 'SOFT', first: 1, last: 2 }, { compound: 'HARD', first: 3, last: 4 }] });
  expect(tyreOn(d, 2)).toBe('SOFT');
  expect(tyreOn(d, 3)).toBe('HARD');
  expect(tyreOn(d, 9)).toBe('HARD');
});

test('officialChanges lists the cars classified lower than where they crossed the line', () => {
  const drivers = [car('AAA', [90, 90], { finish_pos: 1 }), car('PEN', [89, 90], { finish_pos: 2 }), car('CCC', [95, 95], { finish_pos: 3 })];
  expect(officialChanges(drivers)).toEqual([{ driver: 'PEN', crossed: 1, official: 2 }]);
  expect(officialChanges([drivers[0], drivers[2]])).toEqual([]);
});

test('teamColour knows the teams and falls back to grey', () => {
  expect(teamColour('McLaren')).toMatch(/^#/);
  expect(teamColour('Somebody Racing')).toBe('#8a939b');
});
