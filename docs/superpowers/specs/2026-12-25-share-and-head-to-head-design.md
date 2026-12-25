# Shareable scenarios and head-to-head comparison

Step 2 of the enhancement roadmap. Approved in chat ("yes, build it").

## Why

A scenario someone sets up in Strategy Lab (what-if sliders, their own plan, the simulated race they are
watching) is lost on reload and can't be sent to anyone. And the only comparison on offer is "your plan vs the
best one"; people want to ask "which of these two plans, and when?".

## Goals

- Every Strategy Lab setting lives in the URL; a **Copy link** button in the header. Opening the link restores it.
- A head-to-head section: any two plans (ranked plans or your own) on the same 2,000 races: how often A finishes
  ahead, typical margin, a race-by-race margin histogram, and the win rate with and without a safety car or VSC.

## Non-goals

No accounts, no saved scenarios server-side, no export files.

## Design

- URL params on `/lab`: `sc` (0-3), `pit` (5-60), `plan` (own plan, e.g. `M21-H`, `S15-M35-H`), `race` (0-1999),
  `vs` (the two compared plans, `M21-H~M18-H40-M`). Invalid values are ignored (measured values, default plans);
  a pit lap past the race end resets the own plan. Changing circuit or era clears all of them.
- API `POST /api/v2/strategy/compare` `{era, circuit, plans: [A, B], sc_per_race?, pit_loss_s?}` → per plan
  label/compounds/pit_laps/mean; `n_races`; `a_ahead` (share of races A is faster); margin (B − A, seconds:
  positive = A faster) median, p10, p90; histogram `{edges, counts}` of B − A; `neutralised` and `green`
  splits `{races, a_ahead}` (race has any SC/VSC lap or not). Same scenarios as optimize/simulate (common random
  numbers). 422 for illegal or identical plans, or not exactly two.
- Plan code: compound letter + pit lap per stint except the last, joined by `-` (`M21-H`).

## Approaches

Comparison computed (a) in the browser from per-race totals the optimize response would have to ship (2,000 × N
plans, large), or (b) by a dedicated endpoint returning summaries. **Picked (b)**: small responses, one place
for the maths, testable.

## Left to the builder

Histogram bin count (about 30 bins over the 1st-99th percentile), exact layout.
