import { describe, expect, it } from 'vitest';
import { checkLine, correctionLine, coverLabel, passLine, paceFromTeams, undercutBody } from './undercut';

describe('undercut helpers', () => {
  it('says how much quicker a car must be to pass', () => {
    expect(passLine(null)).toBe(null);
    expect(passLine(1.5)).toBe('1.5 s/lap quicker');
    expect(passLine(0.04)).toBe('under 0.1 s/lap quicker');
    expect(passLine(-0.2)).toBe('under 0.1 s/lap quicker');
  });

  it('names each option from the car behind', () => {
    expect(coverLabel('undercut', 1, 20)).toBe('You pit on lap 20, they pit on lap 21');
    expect(coverLabel('overcut', 3, 20)).toBe('They pit on lap 20, you pit on lap 23');
  });

  it('takes the pace gap from two teams', () => {
    const pace = { teams: [{ team: 'A', gap: 0.1 }, { team: 'B', gap: 0.5 }] };
    expect(paceFromTeams(pace, 'A', 'B')).toBeCloseTo(0.4);
    expect(paceFromTeams(pace, 'B', 'A')).toBeCloseTo(-0.4);
    expect(paceFromTeams(pace, 'A', 'Z')).toBe(null);
  });

  it('scores the simulation against simple rules in plain words', () => {
    const c = { n: 157, model: { accuracy: 0.624 }, ahead_keeps: { accuracy: 0.535 }, pit_first: { accuracy: 0.465 } };
    expect(checkLine(c)).toBe('Tested on 157 real undercuts in dry races: the simulation called 62% of them right, '
      + 'against 54% for "the car ahead keeps the place" and 47% for "the car that pits first wins".');
    expect(checkLine({ n: 0 })).toBe(null);
    const held = { ...c, held_out: true, with_pace: 120 };
    expect(checkLine(held)).toBe('Tested on 157 real undercuts in dry races, each predicted with the tyre model '
      + 'and the undercut correction refitted without that race and both cars at their pre-race pace where known (120 of them): the simulation '
      + 'called 62% of them right, against 54% for "the car ahead keeps the place" and 47% for "the car that pits '
      + 'first wins".');
  });

  it('describes the measured correction', () => {
    expect(correctionLine({ at_stop_s: 1.923, per_lap_s: -1.172, n: 157 })).toBe('Corrected by 157 real undercuts: '
      + 'the car ahead pushing on its in-lap costs the car behind 1.9 s, and each lap the car ahead waits gives the '
      + 'car behind 1.2 s back (it had been held up, its pace hidden until it was in clean air).');
    expect(correctionLine(null)).toBe(null);
  });

  it('builds the request, upper-casing tyres and turning text into numbers', () => {
    const b = undercutBody('2026', 'monza', { lap: '20', gap: '1.5', pace: '0.2',
      you: { compound: 'MEDIUM', age: '19', next: 'HARD' }, them: { compound: 'HARD', age: '5', next: 'MEDIUM' } });
    expect(b).toEqual({ era: '2026', circuit: 'monza', lap: 20, gap_s: 1.5, pace_s: 0.2,
      you: { compound: 'MEDIUM', age: 19, next: 'HARD' }, them: { compound: 'HARD', age: 5, next: 'MEDIUM' } });
  });
});
