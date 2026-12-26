import { describe, expect, it } from 'vitest';
import { fieldBody, lossLine, placeLine, rankBody, rankNote, seatOptions } from './traffic';

describe('traffic helpers', () => {
  it('builds the request from a plan and a grid slot', () => {
    const plan = { compounds: ['MEDIUM', 'HARD'], pit_laps: [20], mean: 1 };
    expect(fieldBody('2026', 'monza', plan, '8', '')).toEqual({
      era: '2026', circuit: 'monza', start: 8, plan: { compounds: ['MEDIUM', 'HARD'], pit_laps: [20] },
    });
    expect(fieldBody('2026', 'monza', plan, 3, 'VER').driver).toBe('VER');
  });

  it('says where the car finishes', () => {
    expect(placeLine({ mean: 6.24, p10: 4, p90: 9 })).toBe('P6 on average, P4–P9 in most races');
    expect(placeLine({ mean: 1.02, p10: 1, p90: 1 })).toBe('P1 in almost every race');
  });

  it('says what traffic costs', () => {
    expect(lossLine({ mean: 14.4 })).toBe('About 14 s lost stuck behind other cars');
    expect(lossLine({ mean: 0.3 })).toBe('Almost no time lost in traffic');
  });

  it('lists drivers quickest first', () => {
    const pace = { drivers: [{ driver: 'B', team: 'T2', gap: 0.4 }, { driver: 'A', team: 'T1', gap: -0.2 }] };
    expect(seatOptions(pace).map((d) => d.driver)).toEqual(['A', 'B']);
    expect(seatOptions(null)).toEqual([]);
  });

  it('builds the ranking request without a plan', () => {
    expect(rankBody('2026', 'monza', '12', '')).toEqual({ era: '2026', circuit: 'monza', start: 12 });
    expect(rankBody('2026', 'monza', 3, 'VER').driver).toBe('VER');
  });

  it('says when traffic changes the best plan', () => {
    const fast = { compounds: ['SOFT', 'SOFT', 'HARD'], stops: 2, time_rank: 1, position: { mean: 9.2 } };
    const slow = { compounds: ['MEDIUM', 'HARD'], stops: 1, time_rank: 2, position: { mean: 7.0 } };
    expect(rankNote([slow, fast])).toBe(
      'In traffic, 1-stop · Medium → Hard finishes 2.2 places higher on average than the quickest plan on an '
      + 'empty track (2-stop · Soft → Soft → Hard).');
    expect(rankNote([{ ...fast, position: { mean: 5 } }, slow])).toBe(
      'The quickest plan on an empty track is also the best one in traffic from here.');
    expect(rankNote([])).toBe('');
  });
});
