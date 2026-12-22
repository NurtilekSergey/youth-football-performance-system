# Backend (FastAPI + PostgreSQL)

Implements DIP-21 (backend skeleton: FastAPI app, PostgreSQL schema migration, auth/RBAC),
DIP-22 (KPI engine with unit tests vs a reference dataset) and DIP-24 (recommendation engine with explanations). Design: [ADR-0001](../../docs/adr/0001-backend-and-storage.md),
[architecture](../../docs/07-architecture-and-diagrams.md), [KPI catalogue](../../docs/domain/kpi-catalogue.md).

## Structure
```
app/
  main.py            FastAPI app, routers mounted under /api/v1, GET /health
  core/              settings (env vars), bcrypt password hashing, JWT tokens
  db/, models/       SQLAlchemy models following diagrams/src/04-data-model.mmd
  api/deps.py        current user + role/team access checks (FR-01, NFR-02)
  api/routes/        auth, users, teams, players, test results, sessions, KPIs, recommendations
  kpi/               KPI engine - pure functions, no web/DB code (FR-10, NFR-07)
  rules/             recommendation engine - pure functions, no web/DB code (FR-13, NFR-06)
  services/          load data from the DB, feed the engines, store recommendations
  cli.py             create-admin, seed-demo (synthetic data only)
migrations/          Alembic migrations (0001 = initial schema)
tests/               unit tests (KPI engine, reference dataset) and API/RBAC tests
```

## Run with Docker (recommended)
From the repository root:
```bash
docker compose up --build                     # PostgreSQL + API, migrations run automatically
docker compose exec backend python -m app.cli create-admin --email admin@example.com
docker compose exec backend python -m app.cli seed-demo   # optional synthetic U14 team
```
Open http://localhost:8000/docs, call `POST /api/v1/auth/login`, press **Authorize** and paste the token.

## Run locally without Docker
Needs Python 3.12+ and a PostgreSQL database.
```bash
cd src/backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://yfpm:yfpm@localhost:5432/yfpm APP_SECRET_KEY=<random string>
alembic upgrade head
python -m app.cli create-admin --email admin@example.com
uvicorn app.main:app --reload
```

## Tests
```bash
cd src/backend
pytest                                   # uses in-memory SQLite, no database needed
pytest --cov=app/kpi --cov=app/rules --cov-fail-under=80 # coverage gate used in CI (NFR-07)
```
CI also applies the migrations to a real PostgreSQL and runs `alembic check` (models and migrations match).

## Roles (FR-01)
| Role | Read | Write |
|---|---|---|
| admin | all teams | users, teams, players, tests, sessions |
| analyst | all teams | - (norms/rules editing comes with FR-15) |
| coach | own teams only | players, tests, sessions, decisions of own teams |

A coach requesting another team's data gets HTTP 403.

## KPI engine (app/kpi)
* `catalogue.py` - KPI ids, units, "better" direction, plausible ranges (placeholders, FR-05).
* `normalisation.py` - cohort norm (mean, sample SD; min cohort 15), z-score with *positive = better*, percentile, outlier flag |z| > 3.
* `context.py` - age group (U14 = season year - birth year), chronological age, relative-age quartile, maturity band from % predicted adult height (band limits 88/95 % are placeholders until DIP-23).
* `load.py` - session load RPE x minutes, weekly load and ratio vs previous 4 weeks, attendance %, wellness score and drop vs own 4-week baseline (inputs for rules R-05..R-07).
* `engine.py` - per-KPI summary: latest value, z-score, percentile, cohort, trend, "insufficient data" (< 3 observations, R-09); norm choice order: reference (age group + maturity band) -> reference (age group) -> academy cohort.

Reference norms are empty until DIP-23 delivers the U13-U17 tables, so z-scores currently use the academy's own cohort.
The reference dataset `tests/data/kpi_reference.csv` is synthetic; its expected values were computed independently
with Python's `statistics` module, and the engine must match them within 0.01 (metric M8).

## Recommendation engine (app/rules)
`GET /players/{id}/recommendations` evaluates `config/recommendation-rules.yaml` and returns every rule that fires with its
rule ID, input values and dates, cohort, threshold and rationale. `POST /recommendations/{id}/decision` stores the coach's decision (FR-14).
**Decision support only: the thresholds are placeholders until DIP-23 and coach review.**

* `rule_set.py` - loads the file and rejects unknown metrics, operators, KPIs or rationale fields. A broken file gives HTTP 503 and a log entry.
* `facts.py` - what each rule is evaluated on, computed by the KPI engine. `engine.py` - compares facts with thresholds.

How the draft rules are interpreted:
| Rule | Interpretation |
|---|---|
| R-01..R-04 | z-score of the latest test. Without a norm (fewer than 15 tested players in the age group) there is no z-score and no advice |
| R-05 | The higher ratio of the current week and the last full week. All 4 previous weeks need session records with an RPE for every attended session; a gap in the records is not a spike |
| R-06 | Wellness entries of the last 28 days: the latest 2 against the player's earlier ones |
| R-07 | Sessions of the last 28 days, at least 4 planned |
| R-09 | Replaces a rule whose KPI has fewer than 3 observations. Tests that were never done are reported; load, attendance and wellness stay silent until something is recorded |

**Changing thresholds:** edit the file, **increase `version`** and restart the API. Each version is copied to the `rule_set` table and old
recommendations keep their version. Changed rules under an old version number are refused (HTTP 503).

**Stored recommendations** are never edited. Repeated reads return the same rows. Once a coach has decided, the recommendation and its
decision stay until the player has new data for that KPI, even if the cohort norm moves.
