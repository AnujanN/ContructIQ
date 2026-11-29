# ConstructIQ architecture

## Implemented local slice

```mermaid
flowchart LR
    User[Local browser] --> Web[React / Vite :5173]
    Web -->|same-origin proxy| API[FastAPI :8000]
    API --> Parser[Bounded CSV / XLSX preview]
    Parser --> Calc[Decimal validation and amounts]
    Calc --> Web
    Web --> Export[JSON review download]
```

No application database or uploaded-file persistence is used by this slice. Inputs are
untrusted data; macros/formulas are not executed. Original cells, file hash and source row
are returned with calculated results. Only a small explicitly confirmed preview is run.
The frontend formats Decimal strings without floating-point arithmetic.

Local APIs are opt-in by environment and loopback launch configuration. Production project
APIs must enforce verified identity and organization permissions separately. CORS origin
checks and allowed-host checks protect browser access to the local utility; they do not
replace authentication for a shared deployment.

## Target architecture (not yet implemented)

React uses Supabase Auth for Google sign-in. FastAPI validates the Supabase JWT, applies
centralized membership/role checks and uses SQLAlchemy/Alembic against Supabase PostgreSQL.
Private source files, customer uploads and reports use Supabase Storage. Shared reference
records are separate from organization-owned BOQs, quotes, reviews and analyses.

An outbox transaction creates durable jobs. Celery/Redis executes ingestion and LangGraph
workflows. A Supervisor coordinates BOQ, Rate Intelligence, Procurement, Cost/Risk and
Report specialists. Their typed Python tools perform matching/calculations; models only
interpret validated evidence. PostgreSQL retains run status, evidence, sanitized steps,
versioned inputs and human-review checkpoints.

The database access model must be selected and tested before project persistence:
least-privilege roles, transaction-scoped verified claims where using RLS, no BYPASSRLS
application identity, and no browser business-table bypass. Global source write permissions
are distinct from organization administrator permissions.

Cloud deployment remains deferred by the user's latest instruction.
