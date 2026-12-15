# Finance Manager API: endpoint reference

The live, always-current schema is at `/api/schema/` (Swagger UI at `/api/docs/`). This page adds the behavior notes the schema does not capture.

## Authentication (JWT)

The REST framework is configured to use `JWTAuthentication`.

SimpleJWT configuration:

- Access token lifetime: 1 day
- Refresh token lifetime: 7 days
- Refresh token rotation enabled
- Blacklist after rotation enabled

### Example: create a user + obtain a token

1. Create user:

```bash
curl -X POST http://localhost:8000/finance/user/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "demo_user",
    "user_email": "demo_user@example.com",
    "password": "ChangeMe123!"
  }'
```

2. Obtain tokens:

```bash
curl -X POST http://localhost:8000/api/token/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "demo_user",
    "password": "ChangeMe123!"
  }'
```

3. Call an authenticated endpoint:

```bash
curl -X GET http://localhost:8000/finance/appprofile/ \
  -H "Authorization: Bearer <ACCESS_TOKEN>"
```

## API Endpoints

All finance endpoints are under `/finance/...`.

> Note: payload fields below reflect the DRF serializers implemented in `finance/api_tools/serializers/`.

### Transactions

- `POST /finance/transactions/`
  - Create one transaction or an array of transactions.
  - Notable behavior:
    - Client-supplied `tx_id` and `entry_id` are rejected.
    - Transaction amounts are normalized by type in services/updaters.
  - Payload fields (from `TransactionSetSerializer`):
    - `date` (optional on create; required for PATCH)
    - `description` (optional)
    - `amount` (required)
    - `source` (required)
    - `currency` (required; 3-letter code)
    - `tags` (optional; list of strings)
    - `tx_type` (required; e.g. `EXPENSE`, `INCOME`, `XFER_IN`, `XFER_OUT`)
    - `category` (optional)
    - `bill` (optional)
  - Returns: accepted/rejected/updated plus optional snapshot.

- `GET /finance/transactions/`
  - Retrieve transactions with optional filters via query parameters (see view docs), such as:
    - `tx_type`, `tag_name`, `category`, `source`, `currency_code`
    - date ranges: `start_date`, `end_date`, `date`, `gte`, `lte`
    - time windows: `current_month`, `month`, `year`, `last_month`, `previous_week`

- `GET /finance/transactions/<tx_id>/`
  - Retrieve a single transaction.

- `PATCH /finance/transactions/<tx_id>/`
  - Partially update a transaction identified by `tx_id`.
  - Requires `date` in the request body.
  - Rejects changes to identity fields (`tx_id`, `entry_id`).

- `DELETE /finance/transactions/<tx_id>/`
  - Delete a transaction identified by `tx_id`.

### Upcoming Expenses (Bills)

- `POST /finance/upcoming_expenses/`
  - Create one or more upcoming expenses.
  - Payload fields (from `ExpensePostSerializer`):
    - `name` (required)
    - `amount` (required)
    - `currency` (required)
    - `due_date`, `start_date`, `end_date` (optional)
    - `paid_flag` (optional)
    - `is_recurring` (optional)

- `GET /finance/upcoming_expenses/`
  - List upcoming expenses, with optional filters via query parameters (e.g. `remaining`, `recurring`, `paid_flag`, `for_month`, etc.).

- `PUT /finance/upcoming_expenses/<name>/`
  - Replace mutable fields for an existing expense.

- `PATCH /finance/upcoming_expenses/<name>/`
  - Partially update an expense.

- `DELETE /finance/upcoming_expenses/<name>/`
  - Delete an upcoming expense.

### Payment Sources

- `POST /finance/sources/`
  - Create one or more payment sources.
  - Reserved source name `unknown` is rejected by validation.

- `GET /finance/sources/`
  - List sources for the authenticated user.
  - Optional query filters include `acc_type` and `source`.

- `GET /finance/sources/<source>/`
  - Retrieve a single source.

- `PUT /finance/sources/<source>/`
  - Update mutable fields for an existing source.
  - `unknown` is not allowed to be modified.

- `PATCH /finance/sources/<source>/`
  - Partial update for a source.
  - `unknown` is not allowed to be modified.

- `DELETE /finance/sources/`
  - Deletes a source; the source name is provided in request body under `source`.
  - `unknown` cannot be deleted.

### Categories

- `POST /finance/categories/`
  - Create a category.
  - Payload: `{ "name": "<category_name>" }`

- `GET /finance/categories/`
  - List categories.

- `GET /finance/categories/<cat_name>/`
  - Retrieve a single category.

- `PUT /finance/categories/<cat_name>/`
  - Update/rename a category (by name).

- `PATCH /finance/categories/<cat_name>/`
  - Partially update/rename a category.

- `DELETE /finance/categories/<cat_name>/`
  - Delete a category.

### Tags

- `POST /finance/tags/`
  - Add one or more tags.
  - Payload: `{ "tags": ["groceries", "rent"] }` (case-insensitive; duplicates rejected).

- `GET /finance/tags/`
  - Retrieve tags list.

- `PATCH /finance/tags/`
  - Rename tags or delete tags via mapping object under `tags`:
    - Rename example: `{ "tags": { "oldTag": "newTag" } }`
    - Delete example: `{ "tags": { "obsoleteTag": null } }`
  - The service prevents "rename and delete in the same request".

- `PUT /finance/tags/`
  - Same payload format as PATCH.

- `DELETE /finance/tags/`
  - Same payload format as PATCH/PUT:
    - `{ "tags": { "obsoleteTag": null } }` to delete one or more tags.

### App Profile & Snapshot

- `GET /finance/appprofile/`
  - Returns profile configuration:
    - `spend_accounts` (list)
    - `base_currency` (3-letter code)
    - `timezone`
    - `start_of_week`

- `GET /finance/appprofile/snapshot/`
  - Returns computed dashboard totals (snapshot + transactions and aggregates for the current month).

- `PATCH /finance/appprofile/`
  - Update profile configuration (spend accounts/base currency/timezone and start-of-week).
  - Supported fields (from `user_services.user_update`):
    - `spend_accounts` (list or scalar; lowercased)
    - `base_currency` (3-letter code, uppercased)
    - `timezone`
    - `start_week` (maps to `start_of_week`)

### Other endpoints

These exist in `finance_api/urls.py` but are documented only in the OpenAPI schema (`/api/docs/`) for now:

- `GET /finance/transactions/calendar/`: per-day transaction aggregates over a required date range
- `GET /finance/transactions/visualization/`: chart-ready aggregates over a required date range
- `POST /finance/upcoming_expenses/<name>/catch-up/`: advance an overdue recurring bill by its interval (all missed periods, up to 24, or `periods: 1`)
- `GET /finance/balance-history/`: balance history over time
- `GET /finance/exchange_rates/`: pairwise conversion factors among the currencies the client asks for
- `GET /finance/export/transactions/csv/`, `GET /finance/export/full/`: CSV export and full backup
- `GET/POST /finance/savings-goals/`, `GET/PATCH/DELETE /finance/savings-goals/<id>/`: savings goals
- `GET/PUT/PATCH /finance/dashboard-layout/?device_class=`, `POST /finance/dashboard-layout/reset/`: saved dashboard layouts
- `POST /finance/support/tickets/`, `POST /finance/bug-report/`: in-app support and bug reports
- `/api/auth/`, `/api/auth/registration/`, `/api/auth/google/`, `/api/auth/github/`: dj-rest-auth and social sign-in

## PWA write contract

These settings support the **Advanced PWA** write contract (idempotency + client build window). Leave unset in development unless you are explicitly testing force-upgrade behavior.

| Variable | Purpose |
| --- | --- |
| `CLIENT_BUILD_MIN_WRITE` | When set (e.g. semver `1.3.0` or monotonic CI id), authenticated **mutating** requests under `/finance/` must send `X-Client-Build` at or above this value or receive **409** with `code: CLIENT_BUILD_UNSUPPORTED`. |
| `API_SERVER_BUILD` | Shipped build label exposed on `GET /api/health/` as `api_server_build` (defaults to `dev`). |
| `CLIENT_UPGRADE_DOCUMENTATION_URL` | URL included in **409** responses for operators to override the default. |
| `IDEMPOTENCY_RETENTION_DAYS` | Retention window for stored idempotent replay rows (default `7`). |

## Management commands

The project includes schema/demo bootstrap commands:

- `prod_setup`
  - Validates exchange-rate setup
  - Applies migrations (unless `--no-migrate`)
  - Optionally collects static files (unless `--no-static`)
  - Optionally creates a superuser (via flags + env vars)
- `schema_setup`
  - Runs `prod_setup` prerequisites
  - Seeds demo users and finance data
  - Key flags:
    - `--users` (default: 1000)
    - `--transactions-per-user` (default: 1000)
    - `--categories-per-user` (default: 10)
    - `--tags-per-user` (default: 10)
    - `--sources-per-user` (default: 10)
    - `--upcoming-expenses-per-user` (default: 10)
    - `--batch-size` (default: 2000)
    - `--dry-run`
    - `--skip-conversion-download`

## Load tests (Locust)

The repo includes stress/load testing with Locust plus deterministic seed data:

- `stress_tests/README.md` documents:
  - seeding users/data
  - running Locust profiles (`10, 50, 100, 250, 500, 1000` users)
  - baseline latency/error gates
