# FlipType Workflow Engine

The administration and integration workbench is now included under `admin-ui/` (React/TypeScript + React Flow). Open the standalone UI on **port 3000** after Docker startup. It is separate from Temporal's monitoring UI on port 8233. The complete current implementation report, examples, limitations, and upgrade steps are in [docs/ENHANCEMENT_IMPLEMENTATION.md](docs/ENHANCEMENT_IMPLEMENTATION.md).

The Section 6.1 path is functional: configure and publish a workflow, activate its immutable button-binding revision, upload a Radius Report, extract/review labeled counts, accept a proposed structured result, generate a factual draft from the approved evidence, and accept it through a revision-aware **test-report** adapter. The default provider is explicitly mocked; live FlipType report saving is not enabled.

Independent Python 3.12 / FastAPI / Temporal service for document-backed environmental report drafting. No FlipType frontend or backend code is needed or changed. The implementation lives in pankajpatil22/extraction-workflows and remains independent of the FlipType frontend and backend repositories.

The functional example uploads a **synthetic** building permit PDF, extracts construction year **1987** and current use **warehouse**, persists candidate facts and labels, waits for a professional decision, resolves approved evidence, renders a published prompt, and saves a cited **draft**. The default AI provider is a deterministic mock, clearly identified in every result. It is not a live GPT response.

## Quick start

Prerequisites: Python 3.12+, uv, Docker with Compose. Use an existing checkout; cloud tasks are already isolated and do not need Git worktrees.

```bash
cd /workspace/extraction-workflows
UV_CACHE_DIR=/tmp/fliptype-uv-cache uv sync --frozen
.venv/bin/python -m scripts.init_local
# Ordinary local networks:
docker compose up --build -d
# Check dependencies and migrations (may take a few seconds):
curl --fail http://localhost:8000/health/ready
# Exercise upload, section binding, Temporal execution, EP review, and results:
.venv/bin/python -m scripts.run_demo
# Test unit/API behavior plus real Temporal retries/replay/review/cancellation:
RUN_TEMPORAL_TESTS=1 .venv/bin/pytest -q
# Stop services while keeping data:
docker compose down
```

`init_local` preserves an existing `.env` and otherwise generates independent random development secrets. Never commit `.env`. To configure manually, use `.env.example`; synchronize APP_DB_PASSWORD and DATABASE_URL. Container services use their own database/Temporal addresses. The API and worker share the artifact volume, independent of source files. Re-running the demo reuses matching published assets and uploads a new synthetic document; identical evidence remains source-specific.

In this cloud environment Docker builds need the host's configured CA bundle. Use `./scripts/install.sh`, or:

```bash
BUILDX_CONFIG=/tmp/fliptype-buildx docker build \
  --secret id=build_ca,src=/etc/ssl/certs/ca-certificates.crt \
  -t fliptype-workflow-engine:local .
docker compose up -d --no-build
```

The CA bundle is a temporary BuildKit mount, not embedded credentials. TLS and lockfile artifact hashes remain verified. Temporal's internal local connections are excluded from HTTP proxying explicitly. The admin UI is served by nginx on port **3000**, proxying authenticated API calls to FastAPI. The dev server persists its own SQLite database in its volume, separate from the PostgreSQL application database. Its integrated Web UI listens on port **8233**; API/OpenAPI use **8000** and `/docs`; Temporal gRPC uses **7233**. These ports bind to the host loopback interface. Cloud onboarding does not provide web previews.

For native development, run infrastructure and migrations, then API and worker in separate terminals:

```bash
docker compose up -d app-db temporal
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --port 8000
.venv/bin/python -m app.worker
```

Do not simultaneously run native and container API processes on port 8000. Worker implementations sharing a task queue must remain compatible.

## Architecture and storage

`app/main.py` exposes versioned REST contracts and checks identity/ownership. `app/dispatch.py` recovers persisted execution intents and review signals after outages. `app/workflow.py` interprets pinned sequential plans deterministically. `app/activities.py` runs allowlisted, versioned operations outside the workflow sandbox. `app/documents.py`, `storage.py`, and `ai.py` implement extraction, artifact storage, and provider adapters. `app/schedules.py` reconciles desired schedule state with actual Temporal schedules. `migrations/` contains Alembic migrations; `examples/` contains a PDF, workflow, labels, prompt, and a captured synthetic execution result.

Application metadata is consolidated into scoped, versioned `records` with kind-specific JSON payloads rather than many nearly identical tables. Record kinds cover workflows, prompts, labels, documents, extractions, facts, reviews, executions, activity executions, resolutions, results, schedules, and audit events. `record_links` provides foreign-key provenance/version edges; `fact_label_assignments` supplies foreign keys and an organization/project/report/label resolution index. Composite uniqueness protects version identities and side effects. Business project/report IDs reference an external authority and have no local business-object table. JSON record types are application-validated, not a fully normalized domain schema; see production considerations.

File bodies and extracted content live outside source code. Local storage is the default. `STORAGE_BACKEND=s3`, `S3_BUCKET`, and `S3_PREFIX` select a boto3 S3 adapter using the standard AWS credential chain. The service accepts constrained tenant-prefixed object keys, never arbitrary filesystem paths or URLs. Configure IAM separately. The S3 adapter is implemented but not live-tested in this environment.

## Activities and workflow format

Discover schemas with `GET /api/v1/activities`. Implemented version `1.0.0` types:

- `document.load`, `document.extract_pdf`, `document.extract_docx`, `document.extract_excel`
- `facts.extract`, `facts.assign_labels`, `facts.resolve_labels`
- `control.wait_for_review`
- `ai.execute_prompt`, `ai.validate_output`, `output.save_result`

`examples/sample_document_workflow.json` is a complete sequential graph; replace its published prompt ID before creating it. `scripts/build_examples.py` builds the same definition programmatically. Workflow and prompt assets use an envelope: `{ "key": "...", "version": 1, "data": { ... } }`.

Each node declares `id`, `type`, `version`, `config`, and `inputs`. Input mappings are restricted to `input.document_id` or `steps.<earlier-node>.<output-port>`. Types must match registry ports. `connections` for legacy v1 must describe the exact ordered chain. The v2 schema adds explicit true/false branches with one terminal and validates that every referenced data value dominates its consumer. Editor positions are persisted independently from execution connections. `outputs` maps named workflow outputs to references. Workflow inputs are validated against its JSON Schema. Arbitrary code, unsafe branch references, unknown activity versions, cycles, parallelism, and unrestricted expression evaluation are rejected. V1 retains its sequential-only semantics; v2 supports bounded explicit conditions.

Publishing validates the graph and referenced prompt versions. Published definitions cannot be edited; create a new version. Execution stores the entire selected plan and immutable prompt record ID. Label mappings use `target_version` (defaults to 1), not an implicit moving latest version. Keep `@1.0.0` activity implementations compatible with running workflows; deploy breaking implementations under a new activity/workflow version and separate task queue. Provider operator settings are deployment configuration; recording a model name does not guarantee a provider's underlying model weights remain fixed.

Temporal history carries IDs and small plans, never PDF bytes or extracted text. Activities use bounded retries and timeouts, extraction heartbeats, and persisted step outputs. A review has a 30-day durable timeout. Persisted review decisions are signaled by a retrying dispatcher; an hourly fallback reads the authoritative decision without producing an excessive timer history. Status is available through REST and a Temporal `status` query.

Execution submission uses a database-backed intent and deterministic Temporal workflow ID. A crash between remote start and local acknowledgement is recovered by rejecting duplicate workflow starts. Idempotency-Key is required for manual execution and is scoped to organization/project/report. Reuse with different workflow/inputs returns 409. Database uniqueness and step-result caching prevent duplicate stored facts/results. Remote AI calls can still repeat after a crash before commit; there is no exactly-once provider-call guarantee. Cancellation is best effort for already-running external work.

## Extraction, labels, and review

Uploads support PDF, DOCX, XLSX with 20 MiB default size, format/archive checks, a 500-page PDF limit, bounded extraction size, and worksheet cell limits. PDF extraction preserves page numbers and block coordinates; blank/image-only pages mark the extraction `requires_ocr` and block fact generation. OCR is deferred. DOCX preserves paragraph, heading, and table references without inventing page numbers. Excel retains cell coordinates, formulas, table ranges, and missing cached values distinctly.

Rule extraction accepts schema fields with bounded-time regular expressions containing one capture group. Fields can be strings, integers, numbers, arrays, or booleans. Required unsupported fields fail; no values are invented. AI-assisted extraction validates configured field types and checks that returned evidence excerpts occur in the selected source unit. Semantic correctness still requires professional review. Documents exceeding the extraction bound fail explicitly; large-document chunking is deferred.

Label definitions are tenant-configured metadata with version, validation schema, display metadata, source types, and review requirement. Update definitions by creating a new version; toggle status via `PUT /api/v1/labels/{id}/status`. Facts retain their own source, value, evidence, location, method, uncertainty, and review state. Label assignment does not overwrite earlier evidence.

Resolution policies: `approved_only`, `latest_approved`, `include_pending`, `require_review`. **Every policy preserves conflicting values as conflicts.** Latest selects only among agreeing approved evidence. Pending inclusion marks uncertainty; report-generation activities refuse uncertain facts. Conflict resolution is explicit: `POST /api/v1/facts/resolve-conflict` selects source evidence and records which facts are superseded, actor, and rationale. Originals remain intact.

`control.wait_for_review` persists a review request and releases the HTTP request immediately. Authorized professionals submit `POST /api/v1/reviews/{id}/decision` with `approved`, `rejected`, or `correction_requested`. Approval updates affected facts and resumes; rejection fails the workflow; correction requests keep it waiting. A later approve/reject decision can finalize a correction request. Correct a value through new source-backed facts and explicit conflict resolution; there is no in-place evidence rewriting API. Individual fact reviews are available too, but the review request itself must be finalized to resume a waiting workflow. A signal without a persisted authorized decision cannot approve facts.

## Prompts and AI providers

Prompt templates support only declared `{{ facts.site.current_use }}` placeholders. Full Jinja expressions are rejected. Rendering injects value, approval state, and source fact IDs; only declared labels enter generation. Missing-data policies implemented are `fail` and explicit `unknown`. Review is an explicit durable graph step; automatic missing-data review branching is deferred and unsupported policy values are rejected.

`examples/sample_prompt.json` declares required labels, system instructions, output schema, and review requirement. Publishing freezes that version. `POST /api/v1/prompts/{id}/preview` uses approved stored facts in an authorized context. AI output must be a draft with cited claims. JSON Schema and citation membership are checked before persistence; these checks do not establish semantic entailment. Generated text remains a professional-review-required draft and never overwrites approved FlipType content.

`AI_PROVIDER=mock` is deterministic/offline. For `openai`, set AI_BASE_URL, AI_API_KEY, AI_MODEL. For `azure`, AI_BASE_URL is the resource origin, AI_MODEL is the deployment name, and AZURE_API_VERSION controls the API version. Only operator configuration controls destinations/model selection; workflow JSON cannot contain credentials or arbitrary HTTP URLs. Prompt executions record provider/model, prompt version, evidence references, usage when supplied, and validation outcome. Secrets and document contents are not deliberately logged. Secure Temporal history and database access as sensitive infrastructure.

```bash
# Explicit optional live-provider test, with securely configured environment values:
RUN_REAL_AI_TESTS=1 .venv/bin/pytest -q tests/test_real_provider.py
```

The real OpenAI/Azure and S3 paths have not been exercised without credentials. Normal tests skip the live-provider check; they do not claim it passed.

## Local development without Bearer tokens

Authentication defaults to enabled. For trusted local development only, set these values in `.env`:

```dotenv
APP_ENV=local
AUTH_ENABLED=false
```

Restart/recreate the API after changing them. This combination bypasses the shared JWT dependency for every protected API route (including schedules), supplies the fixed `local-development` administrator in organization `demo`, and removes Bearer security requirements from `/openapi.json` and Swagger `/docs`. No JWT secret is required in this mode. Project/report defaults in this identity are `project-demo` and `report-demo`; tenant ownership checks still apply, so data from other organizations remains inaccessible. Client headers or request bodies cannot change the development identity. Liveness/readiness keep their existing public behavior.

Setting `AUTH_ENABLED=true` restores normal JWT verification even in local development. Every non-local environment enforces JWT authentication; `AUTH_ENABLED=false` with staging, production, or any other non-local value fails configuration validation and API startup. An unset APP_ENV defaults to production. JWT verification, supported roles, tenant scoping, and professional permissions otherwise remain unchanged. There is no authentication middleware; enforcement is through the shared dependency.

```bash
# After changing .env, rebuild the code and recreate the API:
docker compose up -d --build --force-recreate api
# In this cloud environment, use ./scripts/install.sh for the configured build CA trust.
# Focused tests (no external services required):
uv run pytest -q tests/test_auth.py
```

## API and FlipType integration

OpenAPI at `/openapi.json` documents request/response inputs. Main APIs:

| Area | Operations |
| --- | --- |
| Registry | GET activities and activity detail |
| Workflows | Create/list/get/update draft, validate, publish, execute |
| Documents | Upload, register existing configured-storage object, metadata, extractions |
| Labels/facts | Create/version/list labels, toggle status, list/review facts, resolve labels/conflicts |
| Prompts | Create/version/list/get, preview, publish |
| Executions | Status with completed steps, cancel, retrieve results |
| Review | List requests, submit authorized decision |
| Bindings | Create/update binding, list section actions, execute bound action |
| Schedules | Create/list/update/pause/resume/delete |

Example (keep bearer tokens out of logs):

```bash
TOKEN="$(.venv/bin/python -m scripts.create_dev_token)"
curl --fail -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/activities
curl --fail -H "Authorization: Bearer $TOKEN" \
  -F project_id=project-demo -F report_id=report-demo \
  -F file=@examples/synthetic_permit.pdf http://localhost:8000/api/v1/documents/upload
# After publishing a workflow, use its returned UUID:
curl --fail -X POST -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: unique-request-1' \
  -d '{"project_id":"project-demo","report_id":"report-demo","inputs":{"document_id":"DOCUMENT_UUID"}}' \
  http://localhost:8000/api/v1/workflows/WORKFLOW_UUID/execute
```

FlipType's trusted backend issues a short-lived HS256 JWT with `iss=fliptype`, `aud=workflow-engine`, `exp`, `sub`, `org`, `role`, `projects`, and `reports`. Configure a strong shared JWT_SECRET; local token scripts are development-only. Roles are `platform_admin` and `professional`. Admins operate only within the token tenant; professionals require project AND report membership. Never create these claims from untrusted browser parameters. In production use an authenticated identity/authorization authority that signs current permissions; this standalone service validates signed memberships rather than calling a FlipType database. Short-lived tokens bound revocation delay. Protect the JWT signing key and rotate it operationally. JWKS discovery is deferred.

The backend lists section actions via `GET /api/v1/report-types/{report_type}/sections/{section_id}/actions`, then executes `POST /api/v1/reports/{report_id}/sections/{section_id}/actions/{action_id}/execute?report_type=phase_i_esa`. The body supplies authorized project/report/input IDs, not a workflow override. Binding selection pins a published workflow UUID. The API returns 202 with an execution ID. Poll status/results and map typed draft results into existing section fields; do not replace approved report text automatically. Frontend buttons, CORS configuration, and FlipType-specific field mapping remain integration work in the separate FlipType repositories.

Trusted document registration requires a tenant-bound admin service identity, a tenant-prefixed key in configured storage, a supported format, and matching SHA-256. Professionals cannot register arbitrary objects. No public URL import endpoint exists.

## Schedules

Schedules target immutable published workflow IDs and fixed validated scope/inputs. API changes persist desired state; the dispatcher creates/updates/deletes Temporal schedules. Inspect `data.applied` and `data.sync_error` in schedule listings to distinguish persisted intent from Temporal acknowledgement. Cron is five fields; timezone is an IANA identifier. Supported overlap policies: SKIP, BUFFER_ONE, CANCEL_OTHER. Triggers start a registered scheduling workflow that checks current schedule state, creates a scoped execution, and runs the dynamic interpreter as a child, retaining normal approval and source-scope checks. Pausing/deleting prevents future triggers; it does not implicitly approve or cancel existing work. Schedule administration is admin-only. Scoped memberships originate from that trusted administrator, not an expiring end-user token.

`python -m scripts.smoke_schedules` exposes a reusable `run(token, document_id)` helper; it is exercised from Python against the live services to test create, explicit trigger, execution, pause, resume, update, and delete.

## Validation and production considerations

Tests cover real PDF/DOCX/Excel parsing, scanned pages, configurable fact extraction, labels, conflicts, safe templates, missing labels, duplicate execution and activity persistence, ownership boundaries, permissions, graph rejection, schedule validation, real Temporal retry, replay, review signals, and cancellation. The demo separately verifies the actual containerized REST-to-Temporal path with PostgreSQL and persisted results. `examples/verified_execution_result.json` records a real local execution using synthetic evidence and the mock provider.

This is a working initial backend, not a production deployment certification. Before production:

- Replace the development Temporal server with a secured supported deployment/Temporal Cloud; configure TLS/authentication, retention, backups, monitoring, and worker version routing.
- Add organization-wide authorization integration/key rotation, ingress TLS/rate limits, isolated document-processing workers, and operational resource budgets.
- Add database-level tenant policies and further kind-specific relational constraints; current JSON record schemas and internal references are enforced principally in application code. Lists are capped at 500 and do not yet offer cursor pagination.
- Add provider-specific live tests, storage lifecycle/encryption/retention, malware scanning, OCR/chunking where needed, and observability with sensitive-data controls.
- Add advanced graph structures only with an executable deterministic interpreter and tests. The v2 editor and runner support sequential plans, durable review gates, and explicit conditional branches. Parallel graphs and cycles remain rejected. The supplied host write-back is a labeled, revision-aware integration demo; live FlipType save integration remains external.

Migration 002 adds provenance FKs and label-resolution indexes. Migration 003 adds the transactional review outbox and administration index; the new concepts reuse existing scoped records. Apply migrations through Alembic; do not use automatic create_all in application startup. Unit tests create isolated SQLite tables; the demonstrated deployment uses PostgreSQL. Operational database/Temporal snapshots and live processes are separate; restart services in new cloud tasks rather than assuming process survival.

## Next enhancement

The [saved enhancement prompt](docs/NEXT_ENHANCEMENT_PROMPT.md) preserves the requested specification. See the [implementation report](docs/ENHANCEMENT_IMPLEMENTATION.md) for the actual working behavior, validation evidence, and remaining limits; the specification itself is not a completion claim.

The **Report Templates** module adds a visual three-panel designer, versioned organization assignments, typed form/content slots, workflow output mappings, professional proposals/edit history, and actual DOCX/PDF export coordinated through Temporal. See [the implementation and integration guide](docs/REPORT_TEMPLATE_IMPLEMENTATION.md), [sample configuration](examples/report_template_demo/template.json), and generated [DOCX](examples/report_template_demo/section61.docx) / [PDF](examples/report_template_demo/section61.pdf). The example uses synthetic evidence and an explicitly mocked provider, with a recorded professional edit. Live FlipType report saving still requires the authorized host adapter.

For the smallest connectivity check, open **Connection Demo**, click **Create demo workflow and button**, then run **Extract counts & prefill form**. Approve the source evidence, accept the populated form, and reload to verify persistence. See [the Windows walkthrough and proof IDs](docs/CONNECTION_DEMO.md). Setup runs against your own Docker database and uses a clearly marked synthetic PDF without AI credentials.

If Temporal shows **No Workers Running**, see [worker recovery and Windows startup checks](docs/WORKER_TROUBLESHOOTING.md). Starting the API now starts its worker dependency; the Connection Demo also checks actual Temporal pollers before enabling execution.
