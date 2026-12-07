# ConstructIQ implementation plan

Updated 2026-12-07. Current focus is local development and Git.
Budget: zero. User availability: two hours daily, seven-day target. Milestones below are
implementation priorities, not a claim that all original acceptance criteria fit 14 hours.

## Current slice: local BOQ workbench

- React/Vite/TypeScript UI with Tailwind, query state, responsive workbench and setup view.
- FastAPI file inspection, explicit column mapping, original cells and row references.
- CSV UTF-8 and XLSX, worksheet selection, configurable header row, bounded validation.
- Decimal arithmetic, partial totals, mismatch warnings and original amount preservation.
- JSON review export with file SHA-256, formula/parser versions and limitations.
- Synthetic sample clearly labelled throughout the interface and exported metadata.
- Local Git, dependency locks, automated tests, CI definition and Compose definition.
- Optional frontend Supabase OAuth integration; actual authentication remains unverified.
- The first Alembic revision defines the private project and BOQ tables. Each BOQ line
  belongs to a specific upload. The local database integration test exercises revised files,
  parent constraints, duplicate source rows and schema permissions inside a rollback.

## Next milestones

1. **Identity and durable projects:** configure Google OAuth and implement
   server JWT verification, organization/project permissions and isolated file
   authorization. Test at least two organizations and reject cross-tenant reads/writes.
2. **Reference pipeline:** verify official sources/terms; ingest a small checked subset with
   page/edition/type provenance. Persist ingestion runs/rejected rows and idempotent results.
3. **Persistent BOQ and matching:** reuse parser behind authenticated asset/upload workflows;
   add Celery/Redis and outbox. Compare lexical and semantic candidates, preserve matching
   versions and collect human decisions. Honest labelled evaluation, no invented accuracy.
4. **Procurement:** manual/CSV quotations with specification, tax, date and delivery basis;
   compare only compatible records. Keep material quotations separate from composite BSR.
5. **LangGraph:** Supervisor plus five bounded specialist nodes using real typed tools;
   durable checkpoints, review/resume, safe retries and evidence gate. Model choice depends
   on a feasible zero-cost local runtime. Deterministic execution is not claimed as LLM AI.
6. **Integrated report and release:** evidence-backed report, critical workflow/isolation/
   failure tests, measured evaluation, clean local setup and GitHub CI when available.

Tests, documentation and usable screens accompany each slice. Reduce dataset size and
visual polish before compromising provenance or permissions. MCP, Terraform, OCR and
extra regions remain outside the critical path.

## External dependencies / blockers

- Local Supabase PostgreSQL runs the initial migration. Integration tests verify upload
  identity and constraints. Google sign-in and authenticated application writes remain pending.
- Google Cloud OAuth client does not exist yet. No secrets should be posted in chat or Git.
- Official PDFs have not been acquired or verified; prior retrieval attempts timed out.
- No QS reviewer or real BOQ/quote samples exist. Demo inputs are synthetic; any developer
  labels must disclose lack of independent domain review.
- A GitHub remote is configured. Current work and verification run locally.
- Cloud deployment is explicitly deferred, not blocked on a budget approval this session.
