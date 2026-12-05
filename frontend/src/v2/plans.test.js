import { groupMirrors, isMirror } from './plans';

const plan = (label, gap) => ({ label, compounds: label.split('-'), gap_to_best: gap });

test('a plan is the mirror of its reversed order, not of itself', () => {
  expect(isMirror(plan('H-S', 0), plan('S-H', 0))).toBe(true);
  expect(isMirror(plan('M-M', 0), plan('M-M', 0))).toBe(false);
  expect(isMirror(plan('S-M', 0), plan('S-H', 0))).toBe(false);
});

test("the best plan's twin is dropped and later twins fold into one row", () => {
  const ranked = [plan('H-S', 0), plan('S-H', 0.01), plan('S-M', 2.6), plan('M-S', 2.62), plan('M-H-M', 4.2)];
  const rows = groupMirrors(ranked);
  expect(rows.map((r) => r.label)).toEqual(['S-M', 'M-H-M']);
  expect(rows[0].reversed.label).toBe('M-S');
  expect(rows[1].reversed).toBeNull();
});

test('a reversed plan well behind is kept as its own row', () => {
  const rows = groupMirrors([plan('S-M', 0), plan('M-H', 1), plan('M-S', 3)]);
  expect(rows.map((r) => r.label)).toEqual(['M-H', 'M-S']);
});
