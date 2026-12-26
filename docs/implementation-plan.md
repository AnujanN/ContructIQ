# ConstructIQ implementation plan

The 30-day target covers a local demonstration. Keep the release milestones open
until their acceptance checks pass. Cloud deployment remains deferred.

## Current capabilities

- Local CSV and Excel BOQ inspection, decimal calculations, validation and JSON export.
- Supabase email accounts, server-side token verification and organization permissions.
- Atomic BOQ revision saves and read-only reopening. The original workbook bytes are
  still discarded after processing.
- Versioned reference imports, structured PDF and CSV parsing, source tracking and
  duplicate checks. The sample rates are synthetic.
- Single-line TF-IDF retrieval within a selected reference snapshot. Suggestions require
  review. Real-world ranking quality remains unmeasured.

## Milestones

| Target | Deliverables and acceptance checks |
| --- | --- |
| Days 1–7 | Verify eligible official sources, retain provenance, configure Google OAuth and private file storage. Test access from two organizations. |
| Days 8–14 | Label evaluation pairs, compare lexical, semantic and combined ranking, store versioned runs and human decisions. Report measured performance and limitations. |
| Days 15–18 | Support manual and CSV quotations. Check unit, specification, expiry, tax and delivery before comparing costs. Flag anomalies and missing data. |
| Days 19–24 | Add Redis, Celery, a durable job outbox and safe retries. Implement the LangGraph supervisor and five bounded specialists with traceable tools, checkpointing and authorized review. |
| Days 25–27 | Integrate local inference where feasible. Build the cost dashboard and evidence-linked report. Verify totals, permissions and failure paths. |
| Days 28–30 | Validate Docker setup, CI, local monitoring and a clean checkout. Resolve blockers and rehearse the full workflow. |

## Dependencies

Official PDFs require verified copies and suitable terms. Confirm Google OAuth
credentials and the available local inference hardware. Use permitted BOQs and
quotations for realistic validation. Record label provenance and independent
quantity-surveying review when available. Track missing checks explicitly.
Keep the existing local workflow usable when external services are unavailable.
