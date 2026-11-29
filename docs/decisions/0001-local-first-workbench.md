# ADR 0001: Start with a stateless local BOQ workbench

Status: implemented for the first vertical slice, 2026-11-29.

## Context

The user requested local development and Git first, deferring cloud deployment.
There are no configured accounts, source documents, customer inputs or LLM credentials.
The budget is zero and the user's available time is two hours per day for seven days.

## Decision

Deliver a bounded local BOQ inspection utility before authenticated project persistence.
It uses React/TypeScript/Vite and FastAPI. It does not introduce a substitute database,
mock identity, fabricated reference data or simulated agent activity.

The local-only `/api/v1/local/*` endpoints are unauthenticated, stateless utilities.
They are disabled in demo/production environments and the documented launch commands bind
to loopback. They are not tenant APIs and must not be reused as production upload endpoints.
The browser retains the current preview only in memory. The API does not retain a file or
persist an upload. Multipart processing may use transient framework-managed temporary files.

Preview is limited to 2 MiB, 500 data rows, 50 columns, 10 sheets and 20 MiB expanded XLSX
data. This bounded preview is distinct from full persistent ingestion. Background jobs,
durable runs, outbox dispatch and Celery remain required for that later slice.

Supabase PostgreSQL/Auth/Storage remain the chosen persistence and identity services.
Google OAuth requires real provider configuration and must not be represented as verified
until an actual sign-in and server-side JWT verification have passed.

No cloud or paid model dependencies are introduced. Local Git history is sufficient for
this slice; GitHub publishing and CI execution require a repository later.

## Consequences

Users can validate spreadsheets and export a JSON review without accounts or Docker.
They cannot yet save organizations/projects, compare official rates, review matching
candidates, compare supplier quotations or execute an agent analysis. These are explicit
remaining milestones, not completed features. Report exports here are BOQ validation
reviews, not the final cost intelligence reports specified in agent.md.
