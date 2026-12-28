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

### Save and reopen projects

With Docker Desktop running, use the native app and the isolated Supabase PostgreSQL,
Auth and Storage services. Keep the Supabase CLI stack stopped because it uses the same ports.

```powershell
npm run projects:start
npm run dev
```

Open **Workspace setup** at http://127.0.0.1:5173 and choose **Register a new account**.
Use a test address and a unique password. The local Auth service auto-confirms email,
so it does not prove ownership of a real address. No mail is sent. Create an organization
and project, reload, and choose **Projects** to reopen it.

### Save a BOQ revision

1. In **BOQ workbench**, select a CSV or XLSX file, or choose **Try the sample BOQ**.
2. Confirm the sheet, header row and column mapping. Select **Confirm columns & validate**.
3. Fix any errors in the source and validate again. Warnings can be saved. Missing rates
   leave the affected lines out of the calculated subtotal.
4. Select **Choose project to save**, open the target project and choose
   **Save BOQ to this project**. All organization members, including viewers, can
   download the whole file. Remove confidential sheets and hidden columns before saving.
5. Reopen the project and select a revision in **BOQ history** to review or export it.
   Choose **Download original** for the exact CSV or XLSX. For revisions saved before
   file storage was enabled, an editor can attach the original by saving the identical
   file with the same settings again.

The API revalidates the source before writing. The upload record and batches of up to
100 lines share one transaction. If a batch fails, the complete revision rolls back.
Retries with identical project, file content, sheet, header row, mapping, data kind
and parser and formula versions reuse the existing revision. Changes create a new
revision and preserve the previous results.

### Private originals

Run `npm run projects:start` after upgrading and restart the API. Supabase Storage
listens locally on 127.0.0.1 port 54324 and keeps files in the `project_objects`
Docker volume. Preserve this volume, the project database and the local environment
files. The local service credential stays out of frontend configuration.

The API checks project membership for every download, retrieves the original with
a 60-second signed link kept on the server, verifies SHA-256 and returns an attachment.
Files with identical bytes share one object per project. A storage failure during a new
upload rolls back the database changes. The object store and PostgreSQL commit separately.
An interrupted database commit can leave an unreferenced private object. A retry checks
its contents before reusing it.

### Reference rates

Follow the [reference import guide](docs/data-sources.md) to validate CSV, XLSX
or supported PDF tables, load a versioned snapshot and browse **Reference sources**.
The included rates are synthetic. No official price schedule is bundled.

Preview an extract without writing to the database. Run from the repository root
with input paths relative to `backend/`.

```sh
npm run references:review -- examples/reference-demo.csv examples/reference-demo.json
```

Open the HTML report in `artifacts/reference-review/`. It includes source values,
accepted rates, rejection reasons and, for PDFs, images of the selected pages.
Keep reports private. Check the edition, permitted use, missing rows, units and
amounts. Six-column work schedules use the metric pair and show the other rate
for comparison. A report with rejected rows still opens even if the command exits
with status 1.

To guard against changes after review, replace `KEY` with the printed review key.
The optional check covers file contents, manifest settings and parser version.
Import saves accepted rows and records rejections separately.
When private retention is permitted, add `--store-original` to the import command
to copy the source into the separate operator-only `constructiq-source-documents`
bucket. This also works on a repeated import. The existing local raw archive remains
in use. Validation and preview commands never upload files.

```sh
npm run references:import -- examples/reference-demo.csv examples/reference-demo.json --reviewed KEY
```

For XLSX, set `"sheet": "Materials"` to the worksheet name and `"header_row": 1`
to the one-based header position (1–20). Omit `pages`. Use the columns
`code, description, unit, amount, page` in order, with literal values and a
source page within `page_count`. The workbook limit is 2 MiB and 10 sheets,
with up to 500 data rows in the selected sheet.

### Find similar items

Under **Reference sources**, choose a snapshot and enter a description or select
a validated workbench line. Confirm the billing unit and whether the line is a
material or a composite work item. Select **Find candidates**. The synthetic
material snapshot includes a **Try steel example** shortcut.

The local matcher checks the rate category and normalized unit, rejects conflicting
numeric terms and ranks up to three candidates using TF-IDF cosine similarity.
It requires at least one shared descriptive term. Scores measure wording similarity
on a 0–1 scale. Missing specifications, synonyms and complex dimensions can still
lead to incorrect results. Confirm grade, scope, location and validity independently.
This exploratory search saves no decisions and changes no BOQ amounts.

### Evaluate matching

Run `npm run evaluate:matching` from the repository root. The offline evaluator uses
the versioned synthetic cases in `backend/evaluation/v1/` and checks input hashes
before ranking. Results are written to `artifacts/evaluation/v1/report.md` and
`report.json`. No database, account, or model download is needed.

The development split uses four demo materials. The held-out split adds twelve
alternatives to test ranking within a unit. Each positive query has one intended
candidate. No-match and ambiguous cases are reported separately. These fixtures
measure retrieval behavior on synthetic inputs only. Keep the held-out split out
of tuning and use fresh labels to evaluate fixes motivated by its failures.

### Local project services

The startup command generates ignored local settings, starts loopback-only services,
applies migrations, and configures the restricted database login. The database volume
`constructiq-projects_project_data` persists across `npm run projects:stop` and is separate
from the CLI database. Keep `.env.projects` private. The development frontend reads
`VITE_LOCAL_AUTH_URL` from `frontend/.env.development.local`. Configured Supabase URL and
publishable key take precedence. The API reads `backend/.env.projects` with overrides
from `backend/.env`. Restart the development servers after changing configuration.

Run the live checks against these services in a separate PowerShell window.

```powershell
$env:TEST_LOCAL_SUPABASE = "1"
$env:TEST_LOCAL_PROJECTS = "1"
uv run --directory backend pytest
```

The project test creates two disposable local accounts, checks cross-organization denial
and viewer permissions, then removes its fixtures. The API verifies signed access tokens
against Supabase Auth's public keys. PostgreSQL limits reads and writes by membership
using the verified user ID within each transaction. See `docs/google-sso-setup.md`.

### Alternative Supabase CLI database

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
a rollback so its fixtures disappear after it runs. The CLI workflow alone does
not configure the restricted project login or the API issuer.

## Implemented

- Responsive React/TypeScript workbench and same-origin FastAPI proxy.
- UTF-8 CSV and XLSX inspection, explicit mapping, sheet/header selection.
- Original cells and row numbers, SHA-256 fingerprint, parser/formula versions.
- Unit aliases (no guessed conversions), strict numeric validation and Decimal calculations.
- Line-level issues, partial pricing, search/review filters, original-value detail drawer.
- JSON export with data-kind labels, calculated results and limitations.
- Local Supabase sign-in, organization ownership and project creation and retrieval.
- Google SSO wiring is available and still requires provider setup and verification.
- Backend and frontend tests, lockfiles and GitHub Actions workflow definition.

## Deliberate boundaries

Unsaved previews disappear on refresh. A newly saved revision retains the original
file, parsed data, source row numbers, file fingerprint, validation warnings and
calculated values. Framework-managed temporary multipart
files are closed afterward. Do not expose the local API publicly. Its routes are disabled
when `APP_ENV=demo` or `production` or `LOCAL_WORKBENCH_ENABLED=false`.

Limit: 2 MiB, 500 data rows, 50 columns, 10 worksheets, 20 MiB expanded XLSX, headers in
rows 1–20. Use comma-delimited UTF-8 CSV. Formulas are preserved as strings and rejected
in mapped numeric fields; they are never evaluated. Export formula results as values
yourself if that is the intended input. Money uses LKR; tax and delivery are not inferred.
Amounts are rounded per line to two places using ROUND_HALF_UP. Rows with errors or
missing rates are excluded from calculated totals; warnings remain visible.

Verification of the official schedules and Google sign-in, semantic matching,
saved reviews, quotation comparison and LangGraph analysis remain pending.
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
