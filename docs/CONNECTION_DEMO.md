# One workflow, one button, one prefilled form

This demo is created **inside your Windows Docker database when you click setup**. It is not a cloud-only saved configuration and does not require importing JSON or setting up individual bindings manually.

## Start locally

Preserve your existing `.env`, database password, and `15432:5432` host-port change if you made it.

```powershell
cd C:\Extraction-tool\extraction-workflows
git pull origin main
docker compose up -d --build
```

Open `http://localhost:3000`, then **Connection Demo** in the sidebar.

1. As a platform administrator, click **Create demo workflow and button** once. This persists one dedicated published workflow, an active binding, a simple form/template, a typed output mapping, a demo report and a clearly marked synthetic PDF. Repeated setup reuses the same records. Existing report/workflow configuration is preserved.
2. Click **Extract counts & prefill form**. The browser submits the real report action API. The API commits a recoverable execution intent; the dispatcher starts Temporal and the worker executes the saved plan.
3. At **Professional evidence review**, inspect the counts and source evidence. Click **Approve evidence and continue**. This sends a real durable review decision; the workflow resumes through the existing outbox/signal mechanism. Rejection fails the workflow rather than treating inactivity as approval.
4. The **Prefilled demo form** displays the returned values: UST **0 / 2**, LUST **1 / 0**, under **0–1/8 mile** and **1/8–1/4 mile**. These values come from native PDF extraction, not browser fixtures or an AI mock response. You can correct proposed counts before accepting them.
5. Click **Accept and save prefilled form**. The authorized proposal API saves one canonical content revision with the form-field alias. Reload the browser: **Saved accepted values** and its database revision ID must remain.
6. Expand **Connection proof: saved IDs and database receipts**. It shows workflow, binding, source, execution, review, proposal, accepted-content revision and real worker Activity receipt IDs. In Temporal monitoring (`http://localhost:8233`), search the same execution ID to inspect its history.

The form starts empty. It does not simulate processing or prefill the expected fixture values before the workflow returns them. It polls persisted backend status while processing and waiting for review.

## Authentication

Existing local authentication behavior is unchanged. If using explicitly local `APP_ENV=local` / `AUTH_ENABLED=false`, the fixed local development administrator can create and run the demo.

With authentication enabled, use an existing platform-admin token for setup. For a separate professional session, issue a token with the demo's actual scope:

```powershell
uv run python -m scripts.create_dev_token --role professional --project project-demo --report connection-demo
```

A professional token restricted to `report-demo` cannot access `connection-demo`. This is intentional authorization enforcement. Never enable authentication bypass outside local development.

## What is connected

```text
React button
  → POST /api/v1/reports/connection-demo/sections/6.1/actions/demo.extract_counts/execute
  → authenticated binding/version resolution + persisted execution intent
  → Temporal configured workflow
  → resolve source → native extraction → structured facts → label assignment
  → durable professional review → saved result/proposal
  → React prefilled form
  → authorized acceptance API
  → persisted canonical form/content revision
```

The additional setup/state endpoints are `POST /api/v1/connection-demo/setup` and `GET /api/v1/connection-demo`. They use authenticated organization context; clients cannot choose arbitrary tenant IDs. Only platform administrators can seed/publish the demo. The report is `connection-demo`, project `project-demo`, action `demo.extract_counts`, and workflow key `connection-demo-counts`. Only the dedicated `connection-demo-v1` report binding is activated. No existing report's template or workflow binding is changed.

No AI credentials or provider calls are needed for this connectivity test. It proves the wiring using a deterministic, clearly synthetic PDF with known counts. It does **not** prove extraction coverage for arbitrary vendor reports. Reference reports can be inspected later to configure their actual table headings/layout and uncertainty checks. Uploaded reference reports are not automatically used as production evidence by this demo.

If the status stays queued/submitted, check `docker compose logs --tail 100 api worker`. If it says waiting_review, approval is expected. A worker/browser restart does not discard that persisted state. The browser offers the same idempotency key when retrying a start request; failed/cancelled executions permit a new attempt.

## Verification

- API/Activity test verifies idempotent setup, one saved workflow, role/tenant/report isolation, the normal action API, duplicate starts, extraction/review/proposals, and a persisted form revision.
- A real Playwright scenario uses separate admin/professional identities against PostgreSQL, API, Temporal and the worker. It creates the demo, runs the button, approves evidence, checks all four counts, accepts the form, reloads, and verifies six worker Activity receipts and the saved revision.
- Unit execution uses Temporal's ActivityEnvironment; the browser scenario uses the actual running Temporal service. No browser-timer processing simulation is used.

Verification for this change: **91 backend tests passed, 1 live-AI test skipped; 9 frontend tests passed; 3 real browser scenarios passed**, including the dedicated one-button/review/prefill/save/reload scenario. Production frontend and both Docker builds passed. The supplied previous Phase I report is reference material kept outside the repository; the connectivity fixture is synthetic.

If the execution stays Running with only two Temporal history events, follow [worker recovery](WORKER_TROUBLESHOOTING.md). An empty `docker compose ps -a worker` means the worker container needs to be created with `docker compose up -d --build worker`. Existing queued executions resume when their matching worker starts.
