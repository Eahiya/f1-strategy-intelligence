import { cumulative, describeTrack, samplePlans, standingsAt } from './sampleRace';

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
