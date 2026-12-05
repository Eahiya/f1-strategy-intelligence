import { seekTime, cumulative, describeTrack, samplePlans, standingsAt } from './sampleRace';

const plan = (label, laps) => ({ label, compounds: label.split('-'), lap_times: laps });

test('cumulative adds lap times in order', () => {
  expect(cumulative([90, 91, 92.5])).toEqual([90, 181, 273.5]);
});

test('standingsAt orders plans by time after a lap and gives gaps to the leader', () => {
  const plans = [plan('M-H', [90, 90, 90]), plan('H-M', [89, 92, 89])];
  expect(standingsAt(plans, 1).map((s) => [s.index, s.gap])).toEqual([[1, 0], [0, 1]]);
  expect(standingsAt(plans, 2).map((s) => [s.index, s.gap])).toEqual([[0, 0], [1, 1]]);
  expect(standingsAt(plans, 3).map((s) => [s.index, s.gap])).toEqual([[0, 0], [1, 0]]); // a tie keeps plan order
});

test('describeTrack names safety cars and virtual safety cars with their laps', () => {
  expect(describeTrack([])).toBe('A clean race: no safety car or virtual safety car.');
  expect(describeTrack([{ kind: 'SC', first: 12, last: 15 }])).toBe('One safety car (laps 12-15).');
  expect(describeTrack([{ kind: 'SC', first: 3, last: 6 }, { kind: 'VSC', first: 20, last: 20 },
                        { kind: 'SC', first: 40, last: 43 }]))
    .toBe('Two safety cars (laps 3-6 and 40-43) and one virtual safety car (lap 20).');
});

test('samplePlans takes the best plan and the next two different plans', () => {
  const r = (label, gap) => ({ label, compounds: label.split('-'), pit_laps: [20], gap_to_best: gap });
  const ranked = [r('H-S', 0), r('S-H', 0.1), r('M-H', 2), r('H-M', 2.1), r('M-S', 5)];
  expect(samplePlans(ranked).map((p) => p.label)).toEqual(['H-S', 'M-H', 'M-S']);
});

describe('pitSentence', () => {
  const { pitSentence } = require('./sampleRace');
  test('a stop on its planned lap', () => {
    expect(pitSentence({ lap: 34, planned: 34, under: null, reason: null, loss: 21.6 }, 21.6)).toBe('lap 34 (21.6 s)');
  });
  test('a planned stop that happens to fall under a safety car', () => {
    expect(pitSentence({ lap: 20, planned: 20, under: 'SC', reason: null, loss: 14.2 }, 21.6))
      .toBe('lap 20, under the safety car (14.2 s, not 21.6 s)');
  });
  test('a stop brought forward for a safety car', () => {
    expect(pitSentence({ lap: 16, planned: 20, under: 'VSC', reason: 'neutral', loss: 15 }, 21.6))
      .toBe('lap 16 instead of 20, for the virtual safety car (15.0 s, not 21.6 s)');
  });
  test('a stop moved for tyre wear', () => {
    expect(pitSentence({ lap: 29, planned: 34, under: null, reason: 'wear_faster', loss: 21.6 }, 21.6))
      .toBe('lap 29 instead of 34, tyres wearing faster than planned (21.6 s)');
    expect(pitSentence({ lap: 38, planned: 34, under: null, reason: 'wear_slower', loss: 21.6 }, 21.6))
      .toBe('lap 38 instead of 34, tyres lasting longer than planned (21.6 s)');
  });
  test('a stop that only follows an earlier one that moved', () => {
    expect(pitSentence({ lap: 30, planned: 34, expected: 30, under: null, reason: null, loss: 21.6 }, 21.6))
      .toBe('lap 30 (21.6 s)');
  });
  test('a moved stop is compared with where it would have been after earlier changes', () => {
    expect(pitSentence({ lap: 53, planned: 56, expected: 49, under: null, reason: 'wear_slower', loss: 21.6 }, 21.6))
      .toBe('lap 53 instead of 49, tyres lasting longer than planned (21.6 s)');
  });
});

describe('where a plan is on track', () => {
  const { positionAt, pointAlong, leaderLap } = require('./sampleRace');
  // three laps of 100 s; lap 2 includes a 20 s pit stop
  const plan = { lap_times: [100, 120, 100], pits: [{ lap: 2, loss: 20 }] };

  test('part-way round a lap', () => {
    expect(positionAt(plan, 50)).toEqual({ done: 0, frac: 0.5, inPit: false, finished: false });
  });
  test('the racing part of the in-lap, then waiting in the pit', () => {
    expect(positionAt(plan, 150)).toEqual({ done: 1, frac: 0.5, inPit: false, finished: false });
    expect(positionAt(plan, 210)).toEqual({ done: 1, frac: 1, inPit: true, finished: false });
  });
  test('finished after the last lap', () => {
    expect(positionAt(plan, 400)).toEqual({ done: 3, frac: 0, inPit: false, finished: true });
  });
  test('pointAlong interpolates round a closed outline', () => {
    const pts = [[0, 0], [10, 0], [10, 10], [0, 10]];
    expect(pointAlong(pts, 0)).toEqual([0, 0]);
    expect(pointAlong(pts, 0.125)).toEqual([5, 0]);
    expect(pointAlong(pts, 0.875)).toEqual([0, 5]);   // closing edge back to the start
  });
  test('leaderLap is the lap the leader is on, capped at the race distance', () => {
    const other = { lap_times: [110, 110, 110], pits: [] };
    expect(leaderLap([plan, other], 50, 3)).toBe(1);
    expect(leaderLap([plan, other], 105, 3)).toBe(2);
    expect(leaderLap([plan, other], 1000, 3)).toBe(3);
  });
});

describe('seekTime', () => {
  const cums = [[90, 180, 270], [92, 181, 275]];
  it('puts the leader at the start of the chosen lap', () => {
    expect(seekTime(cums, 1, 3)).toBe(0);
    expect(seekTime(cums, 2, 3)).toBe(90);
  });
  it('plays the whole race out when the last lap is chosen, so every plan has finished', () => {
    expect(seekTime(cums, 3, 3)).toBe(275);
  });
});
