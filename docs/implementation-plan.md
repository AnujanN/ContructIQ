# ConstructIQ implementation plan

Work proceeds by completed outcomes. Each phase can span multiple sessions.
The sequence below replaces earlier calendar targets. The local release retains
the original feature scope. Cloud deployment is deferred.

## Current position

**Phase 0 is complete. Phase 1 is next.** The local application supports email
sign-in, organizations, projects, CSV and Excel BOQ validation, revision history,
versioned reference imports and single-line TF-IDF retrieval. Current reference
rates are synthetic. Matching quality on real construction data is unmeasured.

## Phase 1 — Establish matching quality

- [ ] Build a versioned fixture with expected item codes, explicit no-match cases
  and ambiguous cases. Include word order, abbreviations, missing dimensions,
  conflicting sizes, wrong units and material versus composite scope.
- [ ] Separate development examples from held-out examples. Record who supplied
  the labels, the reference snapshot and any uncertainty.
- [ ] Run the lexical baseline reproducibly. Report Precision@1, Recall@3, mean
  reciprocal rank, abstention and review rates with sample counts and failure examples.

**Done when** one command reproduces a report from a fixed dataset. A small synthetic
report establishes the evaluation workflow. It cannot establish real-world accuracy.

## Phase 2 — Verify reference data

- [ ] Obtain permitted copies of Colombo BSR 2026 and the Western Province material
  price list 2025. Check publisher, edition, dates, geography and rate basis.
- [ ] Verify source-specific PDF and spreadsheet extraction against the originals.
  Retain raw files, hashes, page references, rejected rows and import history.
- [ ] Re-import the same input, then a correction. Check a sample against source pages.

**Done when** accepted rates are traceable, the repeat adds no duplicate rates and the
correction preserves earlier values. Record which items received independent review.

## Phase 3 — Complete sign-in and file storage

- [ ] Verify Google OAuth through Supabase, including callback, cancellation, refresh,
  logout and server-side token validation.
- [ ] Retain source originals and private project files in separate Supabase Storage
  locations. Authorize access before issuing short-lived download links.
- [ ] Test expired links, a viewer, an editor and users from different organizations.

**Done when** a permitted user can reopen the original file and unauthorized access
fails in both the application and storage layer.

## Phase 4 — Compare matchers and save reviews

- [ ] Compare TF-IDF, local Sentence Transformer embeddings and hybrid ranking on
  the same labelled examples. Use identical unit, specification and rate-type rules.
- [ ] Extend the benchmark toward 50–100 labelled cases with permitted records.
  Report held-out results, latency, resource use and limitations. Keep human review
  mandatory until there is evidence for a different policy.
- [ ] Match an entire BOQ revision. Store model versions, inputs, ranked candidates,
  scores, evidence and approve, reject or manual selection decisions.

**Done when** the comparison is reproducible and rerunning a BOQ preserves earlier
results and decisions. Verify permissions on review actions.

## Phase 5 — Compare supplier quotations

- [ ] Support manual and CSV quotation entry with evidence, units, quantities,
  specifications, validity dates, location, tax and delivery terms.
- [ ] Calculate comparable totals and variances with decimal arithmetic. Flag
  incomplete offers, expired quotes and outliers. Keep material prices separate
  from composite work rates.

**Done when** a reviewer can reproduce a comparison and see why incompatible offers
were excluded. Cover duplicate imports and small samples.

## Phase 6 — Make long-running work recoverable

- [ ] Run Redis and Celery locally. Track job state in PostgreSQL, publish queued
  work through a transactional outbox and show progress and failures.
- [ ] Move ingestion, batch matching and analysis to bounded, retryable jobs.

**Done when** a worker restart and repeated delivery leave one consistent result
with an auditable history.

## Phase 7 — Coordinate analysis with LangGraph

- [ ] Connect a supervisor and five specialists for BOQs, rates, procurement,
  cost and risk, and reporting. Use typed tools and deterministic calculations.
- [ ] Test a zero-cost local model on the available hardware. Bound steps, retries
  and tool access. Retain evidence and execution traces.
- [ ] Persist checkpoints, pause for human decisions and authorize resume.

**Done when** an analysis can pause, survive restart and resume safely. Unsupported
claims are flagged, unauthorized actions fail and every reported figure is traceable.

## Phase 8 — Deliver the dashboard and report

- [ ] Show cost breakdowns, coverage, comparisons, risks and review status.
- [ ] Export a report linked to the BOQ revision, reference pages, quotes and decisions.
  Distinguish synthetic inputs, published rates, supplier evidence and model commentary.

**Done when** totals reconcile with the underlying lines, partial pricing is explicit
and missing evidence is visible in both dashboard and export.

## Phase 9 — Verify the local release

- [ ] Check Docker startup from a clean checkout, migrations, CI, tests, permissions,
  failure handling, monitoring, local resource use and README instructions.
- [ ] Rehearse the full workflow from sign-in to exported report. Record remaining
  limitations and unresolved external dependencies.

**Done when** a second clean setup can reproduce the demonstration, and the release
checklist distinguishes verified features from outstanding work.

## Working around dependencies

Phases 2 and 3 can proceed independently of Phase 1 and each other. If a publisher,
provider or reviewer is unavailable, leave that check open and continue with synthetic
matching experiments, quotation handling or background jobs. Recheck real data before
making accuracy claims. Phase 7 depends on durable jobs and the matching and quotation
tools. Phase 8 uses their outputs. Phase 9 verifies the integrated system.

At each pause, record the last passing check, the next unfinished task and any blocker.
Resume from that task. A phase closes when its acceptance checks pass.
