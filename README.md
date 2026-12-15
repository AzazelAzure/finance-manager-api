# Finance Manager API

[![API CI](https://github.com/AzazelAzure/finance-manager-api/actions/workflows/api-ci.yml/badge.svg)](https://github.com/AzazelAzure/finance-manager-api/actions/workflows/api-ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![Django 6](https://img.shields.io/badge/django-6.0-green)
![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-lightgrey)

The backend for **Hive Financial Manager**, a multi-currency personal finance app built for people who hold money in more than one currency (the original target was users in the Philippines with PHP and USD accounts).

It tracks payment sources, transactions, upcoming bills and savings goals per user, and keeps a live financial snapshot (total assets, "safe to spend", fee leaks) recalculated in each user's base currency after every write.

**Live app:** [thehivemanager.com](https://thehivemanager.com)  
**Demo:** demo account available on request.  
**Contact:** [patrick@pproctor.com](mailto:patrick@pproctor.com) · [github.com/AzazelAzure](https://github.com/AzazelAzure)

## What it does

- **Multi-currency accounting.** Every amount is stored as a `Decimal` in its own currency and converted to the user's base currency from the ECB daily rate archive. Conversion fails loudly if rates are missing; it never silently falls back.
- **Per-user isolation.** Domain queries go through user-scoped managers, and cross-user access is covered by tests.
- **Financial fidelity.** Transaction IDs are immutable, `PUT` on a transaction is disabled, amounts are sign-normalized by type (expenses and outbound transfers are always negative), and deleting a payment source remaps its transactions to a protected `unknown` source instead of orphaning them.
- **Safe recurring bills.** Auto-deducted bill payments are idempotent on (user, bill, date): concurrent or repeated submissions resolve to one row using a row lock with a savepoint fallback, and the response says whether the row was newly accepted or replaced.
- **Derived views.** Monthly snapshot, calendar and chart aggregates, balance history, savings goals, CSV and full-backup export, saved dashboard layouts.
- **Auth.** JWT (SimpleJWT with refresh rotation and blacklist), plus Google and GitHub sign-in through dj-rest-auth and allauth, and brute-force lockout with django-axes.
- **Operations.** Health endpoint, structured logging with per-user context, Celery jobs for balance snapshots, usage rollups and security alerts, and a Locust load-test suite.

## Architecture

```mermaid
flowchart LR
    C[Web PWA / CLI] -->|JWT| V[DRF views + serializers]
    V --> VAL[Validators<br/>domain rules]
    VAL --> S[Services<br/>read/write orchestration]
    S --> M[(PostgreSQL<br/>user-scoped models)]
    S --> U[Updater + Calculator<br/>snapshot recalculation]
    U --> FX[ECB exchange rates]
    U --> M
    R[(Redis)] --- V
    W[Celery workers] --> M
    R --- W
```

The layers run one way: views handle HTTP and schema, validators enforce domain rules, services orchestrate reads and writes, and the Updater and Calculator recompute balances and the snapshot after every mutation. Money-moving writes (transactions, sources, bills) always go through the service layer.

Code map:

| Path | What lives there |
|---|---|
| `finance/models.py` | Domain models: profile, sources, transactions, upcoming expenses, goals, snapshot |
| `finance/views/` | DRF views, one module per resource |
| `finance/validators/` | Request-level domain validation |
| `finance/services/` | Business logic per resource |
| `finance/logic/` | `Calculator`, `Updater`, currency conversion |
| `finance/management/managers.py` | User-scoped query managers |
| `finance/tasks/` | Celery jobs |
| `finance/tests/` | 83 test modules, about 400 tests |
| `stress_tests/` | Locust load profiles from 10 to 1,000 users |

## Quick start

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Redis running locally (used for cache, throttling and Celery). PostgreSQL is optional; SQLite is used when no `DB_*` variables are set.

```bash
git clone https://github.com/AzazelAzure/finance-manager-api.git
cd finance-manager-api
uv sync --group dev

export SECRET_KEY=dev-only-change-me
export DEBUG=True

uv run python manage.py update_conversion_file   # downloads ECB exchange rates
uv run python manage.py migrate
uv run python manage.py runserver
```

Then open http://localhost:8000/api/docs/ for the interactive Swagger UI.

To load realistic demo data:

```bash
uv run python manage.py schema_setup --users 5 --transactions-per-user 200
```

### Tests

```bash
uv run pytest
```

Keep Redis running for the tests too; some request-level tests use it. CI runs the full suite against a Redis service and also fails if a model change is missing its migration.

### Docker

```bash
docker build -t finance-manager-api .
docker run -p 8000:8000 -e SECRET_KEY=change-me -e REDIS_URL=redis://host.docker.internal:6379/0 \
  -e RUN_MIGRATIONS=1 finance-manager-api
```

The image serves the app with Gunicorn and bundles static files with WhiteNoise. It does not migrate on start unless `RUN_MIGRATIONS=1`; deployed stacks should run `python manage.py migrate` once per release as a separate step so two containers never race on the schema. Set `DJANGO_SERVER=runserver` to use Django's development server instead.

## API at a glance

All finance endpoints are under `/finance/` and require a JWT. Full request and response details are in [docs/API.md](docs/API.md) and the live OpenAPI schema at `/api/schema/`.

| Area | Endpoints |
|---|---|
| Auth | `/api/token/`, `/api/token/refresh/`, `/api/token/verify/`, `/api/auth/`, `/api/auth/google/`, `/api/auth/github/` |
| Transactions | `/finance/transactions/`, `/finance/transactions/<tx_id>/`, `/calendar/`, `/visualization/` |
| Sources | `/finance/sources/`, `/finance/sources/<source>/` |
| Bills | `/finance/upcoming_expenses/`, `/<name>/`, `/<name>/catch-up/` |
| Categories and tags | `/finance/categories/`, `/finance/tags/` |
| Profile and snapshot | `/finance/appprofile/`, `/finance/appprofile/snapshot/`, `/finance/balance-history/` |
| Goals and layout | `/finance/savings-goals/`, `/finance/dashboard-layout/` |
| Export and rates | `/finance/export/transactions/csv/`, `/finance/export/full/`, `/finance/exchange_rates/` |
| Health | `/api/health/` |

Example:

```bash
curl -X POST http://localhost:8000/api/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "demo_user", "password": "ChangeMe123!"}'

curl http://localhost:8000/finance/appprofile/snapshot/ \
  -H "Authorization: Bearer <ACCESS_TOKEN>"
```

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | none | Required |
| `DEBUG` | `False` | |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `REDIS_URL` | `redis://localhost:6379/0` | Cache, throttling, Celery broker |
| `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | SQLite | Set for PostgreSQL |
| `CORS_ALLOWED_ORIGINS` | local dev ports and the app's domains | Comma-separated |
| `REQUIRE_POSTGRES` | off | Set to `1` to fail at startup unless the PostgreSQL variables are all set, instead of silently using SQLite |
| `OBSERVABILITY_TRUST_PROXY_IP` | off | Set to `1` behind a trusted proxy that overwrites `CF-Connecting-IP`/`X-Forwarded-For`; also used for login lockout IPs |
| `RUN_MIGRATIONS`, `DJANGO_SERVER`, `GUNICORN_WORKERS` | `0`, `gunicorn`, `3` | Container entrypoint behaviour |

Client build gating and idempotency settings for the PWA are described in [docs/API.md](docs/API.md#pwa-write-contract).

## How this was built

I designed this API and wrote its base by hand: the architecture and layering, the domain models, the service layer, the multi-currency Calculator and Updater, and the first test suites (January to March 2026, visible in the commit history here and in the earlier `hive_manager` repo). Later work, including the Redis caching, Celery jobs, observability and the newer reporting endpoints, was done by AI coding agents (mainly Cursor, plus Claude) under my direction.

## Status

Feature-complete for the original product scope and in maintenance. Known gaps:

- API paths are not versioned (`/v1/`); versions are tracked by release tags and `CHANGELOG.md`.

## Related repositories

- [finance-manager-web](https://github.com/AzazelAzure/finance-manager-web): React/TypeScript PWA client
- [finance-manager-cli](https://github.com/AzazelAzure/finance-manager-cli): command-line client
- [finance-manager-design-docs](https://github.com/AzazelAzure/finance-manager-design-docs): design documents

## License

[GNU Affero General Public License v3.0 or later](LICENSE).
