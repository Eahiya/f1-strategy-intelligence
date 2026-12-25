# Driver and team pace (roadmap step 5)

Approved in chat ("yes, build it").

## Why

How fast is each car, and each driver in it, race by race? It is worth showing on its own, and step 6
(undercut and track position) needs the pace gap between two cars. A constant pace gap does not change which
strategy is best for one car, so pace only reaches the Strategy Lab if teams also wear tyres differently.

## What gets built

1. **Pace per driver per race.** The per-race tyre fit already estimates every driver's fuel- and
   tyre-corrected pace. Each driver's gap to the field median, with a standard error from the race's residual
   spread, the number of clean laps and the lap-noise persistence. Races whose compound offsets are not
   identified (every car on one set) and drivers with few clean laps are left out.
2. **Pace model, per season.** gap = team pace this round + driver offset within the team + round shift + noise.
   Team pace drifts round to round as a random walk; driver offsets (one per driver and team, so a mid-season
   move is a new seat) are shrunk towards zero. The model is linear and Gaussian, so the posterior is computed
   exactly; its three spreads (team drift, driver spread, race-to-race noise) are chosen by marginal
   likelihood. Draws from the posterior give 80% bands for each team's gap to the fastest car, per round and
   averaged over the season, and for each pair of teammates.
3. **Held-out check.** For each round from the fourth on, fit on earlier rounds only and predict each driver's
   gap (centred per race). Compared with the driver's previous race and their season-to-date average.
4. **Team tyre wear check.** Per era, 5-fold over races: predict each stint's lap-time change from its race's
   tyre curve, with and without a per-team wear factor learnt on the other folds. Kept only if the median
   race's gain beats two robust standard errors and 0.005 s (the test the cliffs failed). If kept, the Strategy
   Lab gets a "Plan for" team picker; if not, the Pace page reports the result and the Lab is unchanged.
5. **Pace page** (`/pace`): season picker; team ranking with bands; round-by-round chart; teammate table; the
   held-out check and the wear check in plain words. API: `GET /api/v2/pace?season=`.

## Approaches considered

- **Exact Gaussian posterior with marginal-likelihood spreads (chosen).** Exact, fast enough to refit for every
  held-out round.
- NumPyro NUTS, like the tyre hierarchy: same model, minutes per fit, which makes the forward check slow.
- Season averages of race gaps: no bands, no upgrades, teammate gaps confounded with which races were run.

## Calls made while building

- Team names are shown as each season had them; the wear check joins a team's names across seasons
  (AlphaTauri, RB, Racing Bulls; Alfa Romeo, Kick Sauber).
- Pace is race pace on clean laps (no traffic, pit or neutralised laps), not qualifying pace.
