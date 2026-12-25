# Foundation: repo cleanup, faster CI, Vite

Step 1 of the enhancement roadmap (cleanup → quick wins → real-race replay →
model accuracy → team pace → undercut → live mode). Approved in chat ("Start 1").

## Why

The repo still carries an earlier, unrelated version of the project (an auth/ML
"platform" in `backend/app`, Docker, nginx, Grafana, load tests, old docs). Anyone
arriving from the README or LinkedIn sees two projects. CI runs a legacy pipeline
whose jobs are skipped or stuck, and the engine suite takes ~20 minutes, which slows
every later step. Create React App is unmaintained.

## Goals

- Only Pitwall remains: `backend/strategy_engine`, `frontend` (src/v2), current docs.
- One CI workflow, fast feedback (< ~8 min for the gating jobs), Node 22.
- Frontend builds and tests with Vite + Vitest; the live site keeps working unchanged.
- Nothing deployed breaks.

## Non-goals

- No change to model, simulator, API responses or UI behaviour.
- No change to Vercel or Railway settings from here.

## Constraints and findings

- The Railway service `f1-strategy-platform` auto-deploys `main` from `backend/` and
  starts `uvicorn app.main:app` (Procfile). **Call:** instead of breaking it, point it
  at the current engine: Procfile starts `strategy_engine.serve:app`, `requirements.txt`
  becomes the minimal serve set plus uvicorn, `runtime.txt` → Python 3.12,
  `nixpacks.toml` removed. Shutting it down stays the user's decision.
- The Vercel API project installs from `pyproject.toml` (`[tool.vercel] entrypoint`);
  untouched.
- The Vercel frontend project is set to the CRA preset and reads `REACT_APP_API_URL`.
  **Call:** `frontend/vercel.json` sets `framework: vite`, `outputDirectory: build`;
  Vite keeps `build/` as output and `envPrefix: ['VITE_', 'REACT_APP_']`, so the
  existing env var keeps working with no dashboard change.

## Approaches considered

- CI speed: (a) split slow tests behind a pytest marker, run fast set on every push
  and the slow set in a parallel job; (b) pytest-xdist only; (c) both. **Picked (c), then changed to sharding**:
  xdist on one runner made each multi-threaded fit slower (25 min). Slow tests now run in five
  matrix shards across machines (slowest ~7 min); fast tests run in their own job (< 1 min). Branch protection does not exist, so both jobs
  simply report.
- Frontend: (a) Vite + Vitest; (b) Next.js. **Pick (a)**: same SPA, smallest change.

## Design

1. Delete: `backend/app`, `backend/test_*.py`, `backend/Dockerfile`, `backend/nixpacks.toml`,
   `backend/data/drivers.json` (if unused), `backend/.env.example` (legacy), root
   `docker-compose.yml`, `deploy.sh`, `.env.example`, `monitoring/`, `nginx/`,
   `notebooks/`, `tests/` (locust), `frontend/Dockerfile`, `frontend/nginx.conf`,
   `frontend/fix.js`, `frontend/eslint_report.json`, `frontend/report.json`,
   `frontend/.env.production`, `frontend/src/components/ErrorBoundary.jsx` if unused,
   outdated docs (`API.md`, `DEPLOYMENT.md`, `ELITE_EDITION_SUMMARY.md`, `ML_MODELS.md`,
   `SECURITY_LAYER_v3.1.md`, `UPGRADE_SUMMARY.md`). `docs/archive` stays. Unused npm
   deps removed (axios, axios-retry, clsx, event-source-polyfill, framer-motion,
   tailwind-merge).
2. CI: delete `ci-cd.yml`; `engine.yml` becomes `ci.yml` with jobs `engine-fast`,
   `engine-slow`, `frontend` (lint, Vitest, build, browser smoke test against a local
   API + preview server). Node 22, pip/npm caches, `concurrency` cancels superseded runs.
3. Vite: `index.html` at frontend root, `vite.config.js`, `src/index.jsx`, scripts
   `dev`/`start`, `build`, `preview`, `test` (vitest), `lint`. ESLint flat config kept
   to the rules CRA enforced (react-hooks).
4. README: run/test commands updated; legacy mentions gone.

## Left to the builder

Which tests count as slow (anything > ~20 s in a `--durations` run); exact ESLint plugin set.
