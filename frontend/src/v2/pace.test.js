import { describe, expect, it } from 'vitest';
import { chartRows, forecastLine, paceLabel, leftOutLine, signedPace, teammateLine, wearLine } from './pace';

const pair = (gap, lo, hi) => ({ team: 'Red Bull Racing', driver: 'VER', teammate: 'PER', races: 18, faster_in: 16, gap, lo, hi });

describe('pace helpers', () => {
  it('labels a gap to the fastest car, calling the fastest car fastest', () => {
    expect(paceLabel(0.004)).toBe('fastest');
    expect(paceLabel(0.434)).toBe('+0.43 s/lap');
  });

  it('signs a race pace measured against the leading car', () => {
    expect(signedPace(0.234)).toBe('+0.23 s');
    expect(signedPace(-0.12)).toBe('−0.12 s');
    expect(signedPace(-0.001)).toBe('+0.00 s');
  });

  it('says a teammate is faster only when the whole band is on one side', () => {
    expect(teammateLine(pair(-0.344, -0.446, -0.24))).toBe('VER faster than PER by 0.34 s/lap');
    expect(teammateLine(pair(-0.06, -0.166, 0.046))).toBe('VER and PER too close to call (VER by 0.06 s/lap)');
  });

  it('builds one chart row per round with each team\'s trend and race pace', () => {
    const teams = [
      { team: 'A', rounds: [{ round: 1, circuit: 'bahrain', gap: 0, trend: 0, measured: true }, { round: 2, circuit: 'jeddah', gap: 0.1, trend: 0.05, measured: false }] },
      { team: 'B', rounds: [{ round: 1, circuit: 'bahrain', gap: 0.4, trend: 0.3, measured: true }, { round: 2, circuit: 'jeddah', gap: 0.2, trend: 0.25, measured: true }] },
    ];
    expect(chartRows(teams)).toEqual([
      { round: 1, circuit: 'bahrain', A: 0, A_race: 0, B: 0.3, B_race: 0.4 },
      { round: 2, circuit: 'jeddah', A: 0.05, B: 0.25, B_race: 0.2 },
    ]);
  });

  it('describes the held-out check honestly, whichever way it went', () => {
    expect(forecastLine({ model: 0.342, last_race: 0.474, season_mean: 0.369, n: 999, races: 53 }))
      .toBe('Predicting each race from the races before it, the model is off by 0.34 s/lap per driver, against 0.47 for "same as last race" and 0.37 for the season average so far (53 races).');
    expect(forecastLine({ model: 0.52, last_race: 0.65, season_mean: 0.50, n: 369, races: 18 }))
      .toContain('The season average so far does as well or better');
    expect(forecastLine({ model: 0.496, last_race: 0.654, season_mean: 0.4997, n: 369, races: 18 }))
      .toContain('about as well as the season average');
    expect(forecastLine({ model: null, n: 0, races: 0 })).toBe(null);
  });

  it('counts races left out in the singular too', () => {
    expect(leftOutLine(1)).toBe('1 race of these regulations is left out: wet, or timing that cannot separate the cars from their tyres.');
    expect(leftOutLine(8)).toMatch(/^8 races of these regulations are left out/);
    expect(leftOutLine(0)).toBe(null);
  });

  it('says whether teams wear their tyres differently', () => {
    expect(wearLine({ kept: false, gain: 0.003, gain_se: 0.0023, races: 63 })).toContain('no clear difference');
    expect(wearLine({ kept: true, gain: 0.02, gain_se: 0.004, races: 63, factors: { McLaren: 0.8 } })).toContain('McLaren');
  });
});
