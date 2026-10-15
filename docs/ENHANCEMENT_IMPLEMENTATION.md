# Workflow Studio: implementation and validation

The canonical repository is `pankajpatil22/extraction-workflows`, checked out here at `/workspace/extraction-workflows`. This extends the existing standalone engine. It does not create a second engine or modify any FlipType frontend/backend repository.

## What works

The administrator uses **Configure Button Workflow** to load/import registered configuration, select a stable action, inspect compatible contracts, create/duplicate/save a draft, configure the React Flow canvas, test a plan against explicit report documents, publish an immutable workflow, and activate a separate binding revision. Publishing never activates a binding. Earlier published versions remain selectable for rollback.

The professional uses a separate **Professional Workbench** with a real backend-authorized test report: upload/select a Radius Report, run a configured section action, inspect actual Temporal state, approve/correct/reject source evidence, inspect a proposal, and explicitly accept/apply it through a revision-aware integration-demo save boundary. Real FastAPI, PostgreSQL, storage and Temporal services are used. Browser polling displays server state; there are no fake processing percentages.

Two independent Section 6.1 actions are registered and implemented:

| Action | Contract / behavior |
| --- | --- |
| `radius.extract_counts` | `radius_document_selection.v1` → `radius_database_counts.v1`: permitted current source → cached extraction → configured table facts → versioned label assignment → durable professional review → proposed structured result. |
| `radius.generate_discussion` | `approved_radius_evidence.v1` → `radius_factual_discussion.v1`: frozen approved counts → published prompt → model → schema/citation checks → proposed factual narrative. No extraction activity is run. |

The synthetic fixture has UST counts **0 and 2**, and LUST counts **1 and 0**, under the exact headings **0-1/8 mile** and **1/8-1/4 mile**. Unknown/unreadable values remain null, with missing-data notices; they do not become zero. Counts are not unique-property totals. Counts-only drafting rejects environmental classification output. Property-detail, aerial analysis and Section 9 buttons are not registered as working features.

## Run locally

Prerequisites: Docker Desktop/Compose, Python 3.12+, uv. Node 24 is needed only for native UI development/tests; the UI Docker image builds its own Node environment.

```bash
git pull
uv sync --frozen
uv run python -m scripts.init_local
docker compose up --build -d
```

`init_local` completes a partially populated `.env` without replacing existing values. It generates local credentials only when missing. If DATABASE_URL already exists but APP_DB_PASSWORD is absent, it asks you to configure the existing local database password instead of guessing or resetting it. Existing Docker database passwords cannot be changed merely by editing `.env`.

Open the **admin/workbench UI on port 3000**. FastAPI/OpenAPI use port 8000; Temporal gRPC uses 7233 and its separate monitoring UI uses 8233. These are local-machine addresses; this cloud onboarding interface does not expose browser previews.

Authentication remains enabled by default. Generate a local token and paste it into the UI login:

```bash
uv run python -m scripts.create_dev_token
# A separate professional token, with the same demo project/report memberships:
uv run python -m scripts.create_dev_token --role professional
```

For explicitly local token-free development, set `.env` to `APP_ENV=local` and `AUTH_ENABLED=false`, then recreate services. This uses a fixed demo-tenant administrator. It is not a role switcher, and non-local disabled-auth configuration fails startup. Use separate signed identities for administration and professional authorization testing.

In this cloud environment, builds require the configured proxy CA. `./scripts/install.sh` runs frozen dependency installation and both verified Docker builds with a temporary CA bundle mount, then starts all services. It does not disable TLS or checksum verification. Native development:

```bash
docker compose up -d app-db temporal
uv run alembic upgrade head
# API terminal:
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# Worker terminal:
uv run python -m app.worker
# UI terminal:
cd admin-ui
npm ci
npm run dev
```

The native UI uses port 5173 and proxies `/api` to the native API. Do not run competing native/container API processes on port 8000, or incompatible workers on the same queue. Keep storage roots consistent when switching profiles; database metadata alone does not move uploaded artifacts.

## Administrator walkthrough

1. In **Configure Button Workflow**, click **Load Section 6.1 example**. This saves real registry records, source rules, schemas, labels, a draft prompt and two draft workflows. Select global scope before loading if you intend to create global starter configuration.
2. In **Professional Workbench**, create the authorized demo report (or use a report provisioned for the signed project/report memberships).
3. Select **Extract Database Counts**, open its designer, inspect nodes/configuration/input mappings, validate, and publish. Then return to configuration and click **Activate button binding**.
4. In **Prompt Assets**, publish the saved factual-count prompt. Then select **Generate Factual Discussion**, publish its workflow and separately activate its binding. Its default prerequisites require approved counts and the accepted count action.
5. For test runs, select the report/sample source in configuration and use **Run explicit test**. A draft is compiled and copied into a test execution without being published or changing production bindings. It cannot apply to a real host report; the only built-in report store is clearly marked as a demonstration.
6. The professional uploads an explicitly classified Radius Report or uses the marked synthetic PDF, executes counts, reviews exact evidence in **Review Queue**, and accepts the proposal into the test report. Discussion then becomes ready and reuses approved evidence. Editing report notes while a draft is being generated demonstrates revision conflicts.

Selections are backed by registry/configuration records. Organizations come from trusted identity claims; this service does not provide a multi-organization directory or an unauthenticated tenant/role selector. Global defaults can be authored only by the trusted platform-admin role. An organization-specific binding overrides a matching global default; an explicitly disabled organization binding does not fall back to global. Exact template matches take precedence within the same scope. Ambiguous records are rejected.

## Designer and configuration semantics

`admin-ui/` uses React, TypeScript, maintained `@xyflow/react`, and Vite. The activity library, execution canvas and properties panel read the real registry. Node IDs, positions, typed mappings and configuration are saved in the backend. Input mapping suggestions come from declared workflow inputs and registered node outputs. Execution edges never implicitly populate input mappings. The label-mapping panel selects actual label versions; published plans pin label record IDs too.

Schema v2 supports one entry and one terminal, sequential steps, durable review gates, and explicit conditional nodes with exactly one true and one false edge. The validator rejects cycles, parallel paths, missing branches, unknown implementations, invalid configuration, incompatible ports and branch-local values that are unavailable on some paths. Conditions allow only exists, equality and explicit boolean checks. It is not an arbitrary expression engine or a general parallel DAG runner. Per-branch data joins/phi expressions are not implemented; use dominating shared values. Counts publication/activation requires a review gate on every path to its structured result.

Drafts may be incomplete; validation/publication identifies affected nodes/mappings. Published workflow/prompt/schema versions are immutable. Label activation status and cache pointers are operational metadata; evidence/source records and superseded revisions are retained. Binding revisions are immutable and activations use an expected revision to prevent lost updates.

The implemented registry extensions are:

- `document.resolve_source`: return only the pinned permitted document selection.
- `document.ensure_extraction`: load a matching extraction or call the existing PDF/DOCX/XLSX extractor.
- `document.prepare_pages`: create protected page images and references without establishing environmental facts.
- `facts.extract_table`: configurable structured table extraction, preserving headings, counts, missing values and source locations.
- `control.condition`: bounded pure condition evaluation, recorded through the existing registered activity mechanism.
- `output.save_facts`: persist a professionally reviewed structured proposal.

Existing extraction, label, prompt, validation, save-result and review operations are reused. The review node creates a request with a short Activity, then waits in Temporal; it never holds a Python extraction process or FastAPI request open.

## Evidence, caching and annotations

Source rules use a registered document classification, allowed formats, evidence/reference purpose, required flag and current-version policy. Missing and multiple sources are explicit readiness errors. A selected file must be eligible in the authorized organization/project/report. Reference-only material is excluded. The cache key includes document identity/version/checksum and extractor implementation/configuration; identical hashes do not cross tenant boundaries. Generic AI fact-cache keys additionally include extraction/schema/configuration, provider, model and endpoint/API revisions. A cache is not a guarantee that a provider's underlying model weights are immutable.

Explicit reprocess creates a new extraction revision. Uploading a new source version marks old dependent facts/proposals stale without changing approved values. Generation and acceptance reject stale evidence. Approving a correction creates a new traceable fact revision and preserves the original extraction/value. Conflicts remain visible; timestamp order never silently resolves conflicting approved values. Existing conflict-resolution APIs record source-specific selections and rationale.

The extractor supports native ruled PDF tables, configured delimited text tables, and Excel cell rows with exact provenance. Matching headings are configurable. Arbitrary vendor layouts, OCR, merged/unreadable tables and unrecognized headings can fail coverage validation; this is exposed rather than fabricated. DOCX has structural references instead of invented page numbers. Excel missing formula caches remain unknown, not calculated by the service.

The document workspace loads authorized original/extracted artifacts. A professional can select an exact text span, assign an existing label/version and typed value, and submit a source-specific annotation. Structured count tables have their own result/review views and reusable label assignment nodes. Reusable extraction rules are edited separately; a manual page annotation never becomes a universal page rule.

PDF region marking uses prepared images from a real Temporal Activity. Stored regions include source/extraction versions, filename, page and normalized top-left coordinates (x right, y down). Zooming/reopening uses the same normalized reference. An image-region label is an image reference, not an environmental fact. Text prompt execution rejects image-region inputs; no visual environmental-analysis provider is implemented.

## Review durability and model evidence

Migration **003** creates `outbox_events` with execution/decision foreign keys, a unique operation key and delivery index, plus an administration lookup index. Actions, manifests, binding heads/revisions, annotations, evidence snapshots, review decisions, acceptances and test reports reuse the existing scoped record model and provenance links. No duplicate workflow/document tables are introduced.

A v2 decision supplies a stable `decision_id`, expected evidence revision, decision and explanation. Corrections are typed replacements keyed by candidate fact ID. The API locks the request, rejects stale/unauthorized revisions, validates pinned label schemas, writes a decision/corrected fact/snapshot and an outbox event in the same transaction. Repeated identical decisions return the original request; changed content under the same ID conflicts. Delivery retries after Temporal outages; duplicate/early signals cannot authorize facts because the runner reloads the committed decision through an Activity. Tests stop a worker, commit/deliver a decision, restart the worker and replay its completed history.

Review deadlines are node-configurable (bounded to 30 days). Rejection, cancellation and expiry do not imply approval. Hourly fallback polling plus durable signals avoids excessive long-running history growth.

Generation resolves only declared approved labels, marks optional unknown inputs explicitly, checks source freshness, and saves a protected immutable evidence/rendered-prompt snapshot. Template syntax is restricted to declared `{{ facts.label.key }}` placeholders. Remote JSON-schema references are rejected. Output schema/citation membership is validated, and invented evidence IDs are rejected. These checks do not prove factual entailment: professional acceptance remains separate. Provider keys and unrestricted source text are not logged by default. Protect database/artifact storage and Temporal infrastructure in deployment.

The default provider is visibly **mock** in the UI, snapshots and results. Live OpenAI/Azure and S3 validation still require credentials and explicit opt-in. Mock output is not represented as a live provider response.

## Report integration and schedules

`integrations/fliptype/contracts.py` is the developer-controlled allowlist for input/output contracts, result handlers and fields. `adapter.py` accepts an `AuthorizedReportSaver` implementation and passes only allowlisted fields with an expected report revision. Administrators cannot configure SQL, arbitrary endpoints, arbitrary code or unrestricted field writes.

The built-in saver targets only the labeled `test_report` store. It records generation, professional acceptance and application as different states. Concurrent edits cause 409 without overwriting content; an already applied acceptance is idempotent. Every proposal carries action, binding/workflow revisions, output contract, evidence IDs, source snapshot and expected report revision.

Live FlipType integration still needs a developer to register/verify the host's real stable action IDs, provide authorized report context/current revisions, map the allowlisted output handlers to the existing save API, and wire buttons/progress/reviews behind a rollout feature flag. No existing FlipType generation path was changed and no live FlipType database is written. Proposed future Section 9 classification structures remain external; missing classifications are never interpreted as “no concerns.”

Temporal schedules are retained. A configured v2 schedule pins an explicit binding ID and published workflow ID, authorized report scope, inputs, timezone and overlap policy. At firing it checks the same source/review prerequisites and creates the normal scoped execution. Changing an active binding does not modify an existing schedule. `PUT /api/v1/schedules/{id}` explicitly changes its pinned configuration; pause/resume/delete remain supported.

## Main route additions/extensions

- Session and administration: `GET /session`, `GET /studio/catalog`, `POST /studio/bootstrap`, `POST /action-manifests`, `GET /actions`, `POST /source-rules`, `POST /extraction-schemas`, `POST /document-classifications`.
- Configuration: extended `POST /section-bindings`, `GET /section-bindings`, `POST /workflows/{id}/duplicate`, `POST /workflows/{id}/test`, draft `PUT /prompts/{id}`; existing workflow/prompt publish routes are reused.
- Context/execution: `GET /reports/{report_id}/sections/{section_id}/actions`, existing action execute path with expected report revision, `GET /executions`, existing execution detail/results/cancel, `GET /executions/{id}/evidence`.
- Review: `GET /reviews/{id}` and revision-aware existing `POST /reviews/{id}/decision`.
- Documents: list/content, protected extraction content/page images, `POST /documents/{id}/annotations`, `PUT /documents/{id}/classification`, `POST /documents/{id}/versions`, `POST /documents/{id}/reprocess` (including explicit page preparation).
- Integration demonstration: test-report list/create/edit, `POST /results/{id}/accept`, `POST /acceptances/{id}/apply`, protected synthetic fixture download.

All paths above are under `/api/v1`. OpenAPI provides exact request contracts. Legacy v1 APIs and the sequential interpreter command path are retained; the new button path uses schema v2.

## Reproduce verification

```bash
# No external services needed:
uv run pytest -q
cd admin-ui
npm ci
npm test
npm run build
cd ..

# Existing real Temporal service, and optionally a disposable-schema PostgreSQL test DB:
RUN_TEMPORAL_TESTS=1 uv run pytest -q
# POSTGRES_TEST_URL can be securely injected for PostgreSQL-specific checks.

# Real browser UI + API + worker + PostgreSQL (backend authentication enabled):
# UI_URL defaults to native Vite :5173; set it to the container UI :3000 as needed.
UI_URL=http://127.0.0.1:3000 uv run python -m scripts.test_admin_e2e
# Linux uses installed /usr/bin/chromium when available. Otherwise:
cd admin-ui
npx playwright install chromium
cd ..
# CHROMIUM_PATH may explicitly select another installed executable.

# REST/Temporal demonstration (configure short-lived DEMO_TOKEN and PROFESSIONAL_TOKEN,
# or use explicitly local disabled-auth mode):
uv run python -m scripts.demo_radius
```

`test_admin_e2e` creates short-lived signed identities in a fresh synthetic tenant and passes them to Playwright via process environment without printing them. It tests separate admin/professional sessions, canvas editing/persistence, explicit publication/activation, real extraction/review/result acceptance, concurrent report-edit rejection, regeneration with cached evidence, exact text annotation and PDF-region persistence across zoom/reload. JWT secrets must match the running backend. Do not run role-separated browser tests with authentication bypass enabled.

Backend tests exercise draft/contract failures, missing/ambiguous/reference-only sources, extraction reuse and explicit reprocess, tenant isolation, exact evidence spans, source staleness, correction provenance, duplicate decisions/outbox delivery, native PDF/Excel table accuracy, missing evidence, incomplete extraction, conflicts and malformed/invented GPT output. Real Temporal tests cover branches, v1/v2 replay, retries, cancellation and worker-restart review recovery. Frontend tests distinguish explicit zero/missing counts and verify mapping/edge serialization, branch handles and API conflict behavior.

Interpreter compatibility: v1 inputs retain the original command path; v2 is selected from the immutable workflow input. The scheduling retry-policy change uses the `bounded-schedule-load-v2` patch marker. Keep old implementations/contract versions stable, replay recorded histories before deployment, and drain/version worker queues before removing old code. There is no claim of general hot-deployment compatibility for arbitrary future interpreter changes or exactly-once external provider execution; a provider response can be requested again after a crash before durable commit.

See `examples/section61_configuration.json` and `examples/section61_verified.json` for captured synthetic configuration/evidence/results from an actual end-to-end run. IDs in those captures belong to that run; use bootstrap/API responses for new installations.

## Verified implementation run

Validation completed against the running Docker stack on 2026-10-15:

- Backend: **69 passed, 1 skipped** with real Temporal and disposable-schema PostgreSQL checks enabled. The skipped test requires explicit live-provider opt-in.
- Frontend: **6 passed**; production TypeScript/Vite build passed.
- Role-separated Playwright: **1 complete browser scenario passed**, including both Section 6.1 actions, review, revision-conflict protection, text annotation, and PDF-region persistence after zoom/reload.
- Separate HTTP/Temporal capture: both proposals accepted into the synthetic test report; discussion reused extraction. Captures are under `examples/section61_*.json`. The provider was explicitly **mock**.
- Pinned v2 Temporal Schedule: create, trigger, completed real execution, pause, resume, explicit version-preserving update, and delete verified. The test schedule was removed.
- Migration 003 applied; Alembic schema comparison reported no pending model changes. Both Docker images built successfully.

Remaining boundaries: no live FlipType repository was changed; its authorized report saver must implement the provided integration adapter. Vendor-specific layouts/OCR, image interpretation, parallel graphs and branch-specific data joins are unsupported. The initial report/template selector targets Phase I ESA v1; arbitrary host templates need registered contracts. Conflict-resolution APIs exist, but a dedicated visual multi-fact resolution form is not included. Scheduling supports API updates; its UI offers create/pause/resume/delete. Live AI and S3 require separate credentialed verification.
