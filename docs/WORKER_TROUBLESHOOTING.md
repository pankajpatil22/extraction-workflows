# Recover a queued workflow on Windows

An empty `docker compose ps -a worker` means this Compose project has no worker container. Temporal can accept a workflow without a worker; its state remains Running with only WorkflowExecutionStarted and WorkflowTaskScheduled events until a worker polls the matching namespace and queue.

From `C:\Extraction-tool\extraction-workflows`, start the missing worker:

```powershell
docker compose up -d --build worker
docker compose ps -a worker
docker compose logs --tail 120 -f worker
```

Look for `READY: polling workflows and activities`, namespace `default`, queue `fliptype-v1`. The existing queued execution should resume; do not submit a duplicate or delete volumes. If startup fails, the worker log is the diagnostic output needed, rather than the Temporal server log.

## Update and restart

```powershell
git pull
docker compose up -d --build --force-recreate worker api admin-ui
docker compose ps
```

If `git pull` reports your previous database-port change conflicts with `docker-compose.yml`, save that edit first:

```powershell
git stash push -m "local compose port before worker fix" -- docker-compose.yml
git pull
```

Keep that stash as a backup. Set `APP_DB_PORT=15432` in `.env` to retain the alternate host database port, then run the restart command above. The database connection inside Docker continues to use `app-db:5432`. Preserve existing `APP_DB_PASSWORD` and other `.env` values. Do not run `docker compose down -v`.

The updated API depends on a healthy worker, which depends on a healthy Temporal server and completed database migrations. Starting just `api` now also creates its worker. The worker retries initial connections, logs its configured queue, restarts after process failure, and publishes a local health heartbeat only when its own workflow and activity pollers are visible.

## Verify the connection

```powershell
docker compose exec -T worker /app/.venv/bin/python -m app.worker_health
docker compose exec -T worker /app/.venv/bin/python -m app.runtime
```

If the worker will not start, inspect Temporal independently:

```powershell
docker compose run --rm --no-deps worker /app/.venv/bin/python -m app.runtime
```

The authenticated `GET /api/v1/runtime/worker` endpoint reports actual namespace, queue and recent pollers. `/health/ready` returns 503 when Temporal or recent worker polling is unavailable. Temporal retains poller information briefly; these remote checks allow up to 120 seconds of poller age and may lag a stopped process. The container health check additionally requires a fresh heartbeat from its own process. Connection Demo displays worker availability and prevents starting a new run when its check reports unavailable.

Open the administration interface at http://localhost:3000 and Temporal at http://localhost:8233. In Connection Demo, run the configured action, approve its evidence, then accept the proposal into the test form. Running while waiting for professional review is expected; inactivity does not approve evidence.

## Verification performed

Backend verification: 98 passed, 1 skipped. Frontend unit tests and production build passed. A Docker recovery smoke test stopped the worker, submitted a real API execution, verified exactly two initial Temporal history events, restarted the worker, approved the evidence, and accepted the populated form. The same execution completed with six persisted activity receipts. It used synthetic PDF evidence and no AI provider calls.

To repeat that intentionally disruptive local check, use a fresh authorized demo tenant, configure `DEMO_TOKEN` (and optionally `PROFESSIONAL_TOKEN`), and run:

```powershell
uv run python -m scripts.smoke_worker_recovery --allow-worker-restart
```

This explicitly stops and starts the local worker; it never deletes volumes or histories. Normal authentication remains enforced unless the existing strictly local authentication setting is enabled.

## Review timers

New executions no longer poll review state on an hourly timer. A review without an explicitly configured `deadline_seconds` waits durably for its decision signal, with no review timer. New count-workflow templates omit the automatic deadline. Approval/rejection and cancellation remain required actions; removing a timer does not approve evidence or complete a pending review.

An explicitly configured deadline remains enforced and creates one deadline timer rather than hourly polling. For an already published plan containing `deadline_seconds`, duplicate/edit the draft, remove that setting, publish and activate the new version to obtain an untimed review. Published plans and running histories are not rewritten. The `signal-driven-review-v1` Temporal patch preserves the prior command path for executions that already entered the old review wait, so their existing timer may remain visible. Those executions can still proceed immediately on a decision signal.

After updating, recreate the worker and API with `docker compose up -d --build --force-recreate worker api`. No database migration is needed.
