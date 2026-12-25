import { describeMargin, describeSplit, planOption } from './compare';

test('the typical margin says who is ahead and by how much', () => {
  expect(describeMargin(4.13)).toBe('4.1 s ahead');
  expect(describeMargin(-2.06)).toBe('2.1 s behind');
  expect(describeMargin(0.02)).toBe('level');
});

test('the safety-car split names both win rates and their race counts', () => {
  expect(describeSplit({ neutralised: { races: 812, a_ahead: 0.41 }, green: { races: 1188, a_ahead: 0.78 } }))
    .toBe('With a safety car or VSC it finishes ahead in 41% of 812 races; without one, in 78% of 1,188.');
});

test('a split with no safety-car races says so instead of quoting an empty rate', () => {
  expect(describeSplit({ neutralised: { races: 0, a_ahead: null }, green: { races: 2000, a_ahead: 0.6 } }))
    .toBe('None of these races had a safety car or VSC; try the What if slider to add some.');
  expect(describeSplit({ neutralised: { races: 2000, a_ahead: 0.55 }, green: { races: 0, a_ahead: null } }))
    .toBe('Every one of these races had a safety car or VSC.');
});

test('a plan option names its stops, tyres and pit laps', () => {
  expect(planOption({ compounds: ['MEDIUM', 'HARD'], pit_laps: [21], stops: 1 }))
    .toEqual({ code: 'M21-H', text: '1-stop · Medium → Hard, pit lap 21' });
  expect(planOption({ compounds: ['SOFT', 'MEDIUM', 'HARD'], pit_laps: [15, 35] }).text)
    .toBe('2-stop · Soft → Medium → Hard, pit laps 15 and 35');
  expect(planOption({ compounds: ['SOFT', 'MEDIUM', 'HARD', 'MEDIUM'], pit_laps: [10, 20, 30] }).text)
    .toBe('3-stop · Soft → Medium → Hard → Medium, pit laps 10, 20 and 30');
});
