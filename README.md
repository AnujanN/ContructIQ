# ConstructIQ

Local BOQ inspection for Sri Lankan construction. The first working slice validates
Excel/CSV quantities and rates, preserves original values, and exports an auditable JSON
review. This is an independent student/portfolio project and not a source of certified rates.

## Run locally

Requirements: Node 22 LTS (installed Node 20.19 also meets this Vite version's minimum),
Python 3.12 or 3.13, and uv. Docker is optional for this first workbench.

From the repository root:

```powershell
npm ci
uv sync --directory backend --frozen
npm run dev
```

Open **http://127.0.0.1:5173**. API docs: **http://127.0.0.1:8000/docs**.
Use **Try the sample BOQ**, confirm the suggested columns, and inspect the validation
results. The sample contains six synthetic lines: one missing rate and one amount
discrepancy. Its calculated partial subtotal is LKR 1,356,500.00 across five lines.
All sample prices are invented for testing and are not market data.

Stop both servers with Ctrl+C. No environment file or account is required for the local
preview. Copy the provided `.env.example` files only when configuring integrations.

### Docker alternative

```powershell
docker compose up --build
```

This starts the API and frontend bound to localhost. The Compose file is for development,
not public deployment. Docker Desktop must be running with its Linux engine. Redis/Celery
will be added when persistent ingestion/analysis jobs are implemented.

Stop containers with `docker compose stop`. Use either Docker or `npm run dev`, not both
at once, because they use the same ports. The Docker frontend uses a built-in development
server and must be rebuilt after source changes; `npm run dev` offers host-file hot reload.

### Local database schema

The CLI is locked as a project dependency. Local configuration is already included; start:

```powershell
# Once per machine (already created on this development machine)
docker network create -o "com.docker.network.bridge.host_binding_ipv4=127.0.0.1" constructiq-loopback
npm run db:start
```

This starts local PostgreSQL. For work requiring Auth and Storage, stop the database
with `npm run supabase:stop`, then start the full stack with `npm run supabase:start`.

Check `docker port supabase_db_constructiq` after startup. On the tested Windows Docker
Desktop installation it reported `0.0.0.0:54322` and `[::]:54322` even with the
loopback network option. Use a trusted network during development and stop the services
with `npm run supabase:stop` after use. The local database volume persists across stops.
Apply and inspect the schema from the repository root:

```powershell
uv run --directory backend alembic upgrade head
uv run --directory backend alembic current
$env:TEST_LOCAL_SUPABASE = "1"
uv run --directory backend pytest tests/test_database.py
```

The migration creates organizations, memberships, projects, BOQ uploads and lines in
the private `constructiq` schema. Each revision has its own upload ID. The combination
of upload ID, sheet and row number identifies a source line. The integration test uses
a rollback so its fixtures disappear after it runs. The workbench still uses its
in-memory preview pending authenticated project APIs. See `docs/google-sso-setup.md`.

## Implemented

- Responsive React/TypeScript workbench and same-origin FastAPI proxy.
- UTF-8 CSV and XLSX inspection, explicit mapping, sheet/header selection.
- Original cells and row numbers, SHA-256 fingerprint, parser/formula versions.
- Unit aliases (no guessed conversions), strict numeric validation and Decimal calculations.
- Line-level issues, partial pricing, search/review filters, original-value detail drawer.
- JSON export with data-kind labels, calculated results and limitations.
- Optional Supabase frontend sign-in wiring; real Google SSO is not yet verified.
- Backend and frontend tests, lockfiles and GitHub Actions workflow definition.

## Deliberate boundaries

This local workbench does **not save** uploads or projects. Browser state disappears on
refresh. The API processes a file for each request; framework-managed temporary multipart
files are closed afterward. Do not expose the local API publicly. Its routes are disabled
when `APP_ENV=demo` or `production` or `LOCAL_WORKBENCH_ENABLED=false`.

Limit: 2 MiB, 500 data rows, 50 columns, 10 worksheets, 20 MiB expanded XLSX, headers in
rows 1–20. Use comma-delimited UTF-8 CSV. Formulas are preserved as strings and rejected
in mapped numeric fields; they are never evaluated. Export formula results as values
yourself if that is the intended input. Money uses LKR; tax and delivery are not inferred.
Amounts are rounded per line to two places using ROUND_HALF_UP. Rows with errors or
missing rates are excluded from calculated totals; warnings remain visible.

Official reference ingestion, organizations/projects, tenant authorization, authenticated
private storage, matching, quotation comparison and LangGraph analysis remain pending.
The UI explicitly distinguishes these from implemented features. Cloud deployment is deferred.

## Checks

```powershell
npm run test
npm run lint
npm run build
```

Use `npm run format` to format Python and frontend source. CI runs backend tests/format/lint,
frontend tests/type checks/lint/build, and container builds. The live database test runs
separately against the local migrated instance using the command above.

## Project documentation

- [Implementation plan](docs/implementation-plan.md)
- [Architecture](docs/architecture.md)
- [Data sources](docs/data-sources.md)
- [Google SSO setup](docs/google-sso-setup.md)
- [Local-first decision](docs/decisions/0001-local-first-workbench.md)
- [Verification results and limits](docs/verification.md)
- [Original product brief](agent.md)

Keep `.env` files, credentials, raw customer BOQs and quotations out of Git. The committed
sample is intentionally synthetic. Future schema changes use Alembic and Supabase;
no alternative application database has been introduced.
