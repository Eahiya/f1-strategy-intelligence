# Contributing to Pitwall

Thanks for your interest in Pitwall. Bug reports, ideas and pull requests are all welcome. By taking part you agree
to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Report a bug.** Open an issue with the page, the circuit or race, what you expected and what happened. A
  link copied with **Copy link to this scenario** reproduces the exact view.
- **Question a result.** If a recommended strategy looks wrong, say which race and why: what the teams did, the
  weather, or a safety car the model could not know about. These reports are how the model gets better.
- **Suggest a feature.** Open an issue before building anything large, so we can agree on the approach first.
- **Send a fix.** Small fixes (typos, wording, a broken layout) can go straight to a pull request.

## Set up

Follow [Getting started](README.md#getting-started) in the README. In short:

```bash
cd backend
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/uvicorn strategy_engine.serve:app --port 8000
```

```bash
cd frontend
npm install
REACT_APP_API_URL=http://localhost:8000 npm start
```

The fitted models are committed, so you only need the fitting stack (`requirements-fit.txt`) if you change the
models themselves.

## Before you open a pull request

Run the checks that cover what you changed:

```bash
cd backend && venv/bin/pytest strategy_engine/tests -m "not slow"
```

```bash
cd frontend && npm test && npm run lint && npm run build
```

```bash
cd frontend && BASE_URL=http://localhost:3000 node scripts/smoke.mjs
```

The smoke test drives every screen in a real browser, with the API and the app both running. CI runs all of
these, plus the slow model fits and backtests, on every pull request.

## Guidelines

- **Keep pull requests focused.** One change per pull request, with a short description of what changed and why.
- **Add tests with behaviour changes.** Engine tests live in `backend/strategy_engine/tests/`; frontend logic is
  tested next to it in `frontend/src/v2/*.test.js`. Write the failing test first where you can.
- **Model changes need held-out numbers.** If you change the tyre model, the simulator or the optimiser, run the
  backtest and put the before and after figures in the pull request (pit timing, stop-count accuracy,
  calibration). A change that only helps on the races it was fitted to will not be merged.
- **Write for fans, not engineers.** Text in the app uses plain words and sentence case, and says what something
  means for the race ("the car behind loses 1.9 s around the stops") rather than how it is computed.
- **Don't commit secrets or downloaded data.** The pipeline fetches race data from the public APIs; only the fitted
  artifacts in `backend/strategy_engine/artifacts/` are committed.

## Licence

Pitwall is released under the [MIT License](LICENSE). By contributing, you agree that your contributions are
licensed under the same terms.
