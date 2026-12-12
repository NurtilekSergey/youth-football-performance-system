# Backend (FastAPI + PostgreSQL)

Implements DIP-21 (backend skeleton: FastAPI app, PostgreSQL schema migration, auth/RBAC) and
DIP-22 (KPI engine with unit tests vs a reference dataset). Design: [ADR-0001](../../docs/adr/0001-backend-and-storage.md),
[architecture](../../docs/07-architecture-and-diagrams.md), [KPI catalogue](../../docs/domain/kpi-catalogue.md).

## Structure
```
app/
  main.py            FastAPI app, routers mounted under /api/v1, GET /health
  core/              settings (env vars), bcrypt password hashing, JWT tokens
  db/, models/       SQLAlchemy models following diagrams/src/04-data-model.mmd
  api/deps.py        current user + role/team access checks (FR-01, NFR-02)
  api/routes/        auth, users, teams, players, test results, sessions, KPIs
  kpi/               KPI engine - pure functions, no web/DB code (FR-10, NFR-07)
  services/kpis.py   loads data from the DB and feeds the KPI engine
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
pytest --cov=app/kpi --cov-fail-under=80 # coverage gate used in CI (NFR-07)
```
CI also applies the migrations to a real PostgreSQL and runs `alembic check` (models and migrations match).

## Roles (FR-01)
| Role | Read | Write |
|---|---|---|
| admin | all teams | users, teams, players, tests, sessions |
| analyst | all teams | - (norms/rules editing comes with FR-15) |
| coach | own teams only | players, tests, sessions of own teams |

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
