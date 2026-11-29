# Local foundation verification

Date: 2026-11-29. Scope: stateless local BOQ workbench only.

| Check | Result |
| --- | --- |
| `npm run test` | 29 backend tests and 3 frontend tests passed |
| `npm run lint` | Ruff lint/format, ESLint, Prettier and TypeScript checks passed |
| `npm run build` | Production frontend build passed |
| `npm audit` / patched installation audit | Zero reported JavaScript vulnerabilities after updating Vitest to 4.1.12 |
| `docker compose config --quiet` | Passed |
| `docker compose build` | API and frontend images built successfully |
| `docker compose up -d --wait` | Containers started; API healthy, frontend HTTP 200, proxied readiness HTTP 200 |
| Direct local smoke test | Frontend HTTP 200; proxied readiness returned local/stateless mode |
| Browser workflow | Synthetic sample loaded; mapping confirmed; six rows, five priced lines, two review warnings, subtotal LKR 1,356,500.00 |
| Browser evidence review | Review filter reduced six rows to two; source row, original cells, discrepancy, formula and hash visible |
| JSON export | Component integration test verifies download invocation, original hash, exact subtotal and limitations; native browser download-event automation timed out |

Backend tests cover CSV/XLSX, sheet selection, duplicate headers, preserved original values,
Decimal rounding and large totals, invalid/missing values, formula rejection, archive limits,
row limits, duplicate mappings, oversized/chunked uploads, cross-origin denial and disabling
local endpoints outside local/test environments. Frontend tests cover the mapping confirmation
gate, server warnings, original-value detail, clearing state, stale-preview invalidation,
JSON export provenance and exact large-number formatting.

The test dependency currently emits a Starlette deprecation warning for the HTTPX-backed
test client. Tests pass; no production API behavior is inferred from this warning.

Google OAuth, database migrations, tenant isolation, source extraction, matching evaluation,
Celery and LangGraph are not implemented/verified in this slice. GitHub Actions is authored
but has not run remotely. Local UI checks do not establish production readiness.
