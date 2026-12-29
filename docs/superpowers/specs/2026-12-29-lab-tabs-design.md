# Strategy Lab: tabs, shorter text, bigger race map

**Status:** approved in conversation (2026-12-29).

## Why
The Strategy Lab stacks nine tools on one page, about 4,700 px tall on desktop and about 7,000 px on a phone.
Someone opening the link from a LinkedIn post should understand it in seconds and find the fun parts without
scrolling. The What-if sliders change the recommendation, but they sit eight sections below it, so their effect
is never on screen.

## Goals
- Split the Lab into four tabs under the circuit header:
  - **Plan:** the recommendation, the What-if sliders beside it (below it on narrow screens), other plans, and the
    two charts.
  - **Watch:** the simulated race, with a much bigger track map and the standings beside it.
  - **Compare:** head-to-head and "Try your own plan".
  - **Race craft:** the undercut tool and "Race the field".
- The tab bar stays on screen while scrolling on desktop. On a phone it scrolls sideways.
- Each tab has its own link (`?tab=watch`), kept in "Copy link to this scenario".
- Section intros shrink to one line. The rest goes behind a "How this works" toggle.

## Non-goals
- No changes to the other pages, the engine or the API.
- No new features.

## Anti-goals
- Breaking shared links. Old links without `tab` must still open on what they shared: a link with `plan` or `vs`
  opens on Compare, a link with `race` opens on Watch, and anything else opens on Plan.
- Losing work when switching tabs. An undercut or traffic result must still be there when you come back.

## Approach (decided)
Tabs inside the existing page, rather than separate routes or a single page with jump links:
- Separate routes would reload the optimizer per page and break existing links.
- Jump links keep the long page, which is the problem.

The calls I made:
- A tab mounts the first time it is opened and then stays mounted but hidden, so its state survives tab switches.
- The simulated race pauses while its tab is hidden.
- The `tab` param is kept when the circuit changes. Scenario keys are still cleared, as today.

## Left to the builder
Exact spacing, the toggle's styling and the map's maximum height, kept consistent with the existing dark theme.
