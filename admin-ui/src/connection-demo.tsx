import { useEffect, useState } from "react";
import { request, artifact, pretty } from "./api";
import { CountsTable } from "./evidence";
import { ValueEditor } from "./report-templates";
const SLOT = "report.section_6_1.database_table";
export function ConnectionDemo({ admin }: { admin: boolean }) {
  const [data, setData] = useState<any>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [edited, setEdited] = useState<any>(),
    [reason, setReason] = useState("Verified the synthetic source counts"),
    [notice, setNotice] = useState("");
  const [worker, setWorker] = useState<any>(null);
  useEffect(() => {
    let stopped = false;
    const check = () =>
      request("/runtime/worker")
        .then((x) => {
          if (!stopped) setWorker(x);
        })
        .catch(() => {
          if (!stopped)
            setWorker({
              ready: false,
              message: "Cannot check worker connectivity",
            });
        });
    check();
    const timer = setInterval(check, 5000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, []);
  const load = async () => {
    const x = await request("/connection-demo");
    if (x.execution && ["failed", "cancelled"].includes(x.execution.status)) {
      sessionStorage.removeItem(
        "connection-demo-key:" + x.execution.data.report_revision,
      );
    }
    setData(x);
    return x;
  };
  const run = async (fn: () => Promise<any>) => {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      await fn();
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, []);
  const execution = data?.execution;
  useEffect(() => {
    if (
      !execution ||
      ["completed", "failed", "cancelled"].includes(execution.status)
    )
      return;
    const timer = setInterval(
      () => load().catch((e) => setError(e.message)),
      1000,
    );
    return () => clearInterval(timer);
  }, [execution?.id, execution?.status]);
  useEffect(() => setEdited(undefined), [data?.proposals?.[0]?.id]);
  if (!data && !error)
    return <div className="panel">Loading saved connection demo…</div>;
  const review = data?.reviews?.find((r: any) =>
    ["pending", "correction_requested"].includes(r.status),
  );
  const proposal = data?.proposals?.[0];
  const proposed = proposal?.data.changes[SLOT];
  const active =
    execution &&
    !["completed", "failed", "cancelled"].includes(execution.status);
  return (
    <div>
      <section className="panel">
        <span className="eyebrow">
          ONE WORKFLOW · ONE BUTTON · REAL SERVICES
        </span>
        <h2>Connection Demo</h2>
        <p>
          A marked synthetic PDF goes through the FastAPI action API, a real
          Temporal workflow, document extraction, durable review, and a saved
          form proposal. No AI credentials are needed.
        </p>
        {error && (
          <div role="alert" className="notice error">
            {error}
          </div>
        )}
        {worker && !worker.ready && (
          <div role="alert" className="notice error">
            <strong>Worker unavailable: </strong>
            {worker.message}
            <p>
              Queue: {worker.task_queue || "fliptype-v1"}. Existing executions
              are queued, not failed. Run{" "}
              <code>docker compose logs --tail 120 worker</code> and start the
              worker service.
            </p>
          </div>
        )}
        {worker?.ready && (
          <p>
            Temporal connection: workflow and activity pollers detected on{" "}
            <code>{worker.task_queue}</code>.
          </p>
        )}
        {notice && (
          <div role="status" className="notice">
            {notice}
          </div>
        )}
        {!data?.configured ? (
          <>
            <p>
              Create a dedicated demo report, published workflow, active button
              binding, source, and form mapping in this database. Existing
              reports and bindings are preserved.
            </p>
            <button
              className="primary"
              disabled={!admin || busy}
              onClick={() =>
                run(async () => {
                  await request("/connection-demo/setup", "POST");
                  setNotice(
                    "Demo saved and activated in this backend database",
                  );
                })
              }
            >
              Create demo workflow and button
            </button>
            {!admin && (
              <p>
                A platform administrator must create the demo first.
                Professional tokens need project-demo / connection-demo access.
              </p>
            )}
          </>
        ) : (
          <>
            <p>
              <strong>Saved workflow:</strong> {data.workflow.data.name} · v
              {data.workflow.version}
            </p>
            <p>
              <strong>Source:</strong> {data.document.data.filename} · synthetic
              fixture
            </p>
            <button
              onClick={() =>
                run(async () => {
                  const u = await artifact(
                    "/documents/" + data.document.id + "/content",
                  );
                  const a = document.createElement("a");
                  a.href = u;
                  a.download = data.document.data.filename;
                  a.click();
                  setTimeout(() => URL.revokeObjectURL(u), 1000);
                })
              }
            >
              Download source PDF
            </button>
            <button
              className="primary"
              disabled={busy || active || !worker?.ready}
              onClick={() =>
                run(async () => {
                  const fresh = await load();
                  const r = fresh.report;
                  const storageKey = "connection-demo-key:" + r.data.revision;
                  const key =
                    sessionStorage.getItem(storageKey) || crypto.randomUUID();
                  sessionStorage.setItem(storageKey, key);
                  await request(
                    "/reports/" +
                      r.report_id +
                      "/sections/6.1/actions/" +
                      fresh.setup.data.action_id +
                      "/execute",
                    "POST",
                    {
                      project_id: r.project_id,
                      report_id: r.report_id,
                      expected_report_revision: r.data.revision,
                      inputs: { document_id: fresh.document.id },
                    },
                    { "Idempotency-Key": key },
                  );
                  setNotice(
                    "Execution submitted. Status below comes from the backend database.",
                  );
                })
              }
            >
              {active ? "Workflow running…" : "Extract counts & prefill form"}
            </button>
            <button disabled={busy} onClick={() => run(load)}>
              Reload saved state
            </button>
            <p>
              Expected fixture values: UST <strong>0 / 2</strong>; LUST{" "}
              <strong>1 / 0</strong>. The form below is populated only from
              returned workflow results.
            </p>
          </>
        )}
      </section>
      {data?.configured && (
        <>
          <section className="panel">
            <h2>Actual execution</h2>
            <p>
              <strong>Status:</strong>{" "}
              <span data-testid="connection-status">
                {execution?.status || "Not started"}
              </span>
              {execution?.data.current_node
                ? " · current step: " + execution.data.current_node
                : ""}
            </p>
            <ol>
              {data.workflow.data.activities.map((n: any) => {
                const completed = data.activities.some(
                  (a: any) => a.data.node_id === n.id,
                );
                return (
                  <li key={n.id}>
                    <strong>{n.type}</strong> ·{" "}
                    {completed
                      ? "Activity receipt saved"
                      : execution?.data.current_node === n.id
                        ? "Current step"
                        : "Not reached"}
                  </li>
                );
              })}
            </ol>
            {execution?.status === "failed" && (
              <pre>
                {pretty(execution.data.last_error || execution.data.error)}
              </pre>
            )}
            {review && (
              <div className="rt-field">
                <h3>Professional evidence review</h3>
                <p>
                  The workflow is waiting durably in Temporal. Closing this page
                  does not approve anything or lose the review.
                </p>
                {data.facts.map((f: any) => (
                  <div key={f.id}>
                    <CountsTable value={f.data.value} />
                    <details>
                      <summary>Original source evidence</summary>
                      <pre>
                        {pretty({
                          filename: f.data.filename,
                          location: f.data.location,
                          evidence: f.data.evidence,
                        })}
                      </pre>
                    </details>
                  </div>
                ))}
                <label>
                  Review explanation
                  <input
                    aria-label="Demo review explanation"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
                {["approved", "rejected"].map((decision) => (
                  <button
                    key={decision}
                    disabled={busy || !reason.trim()}
                    onClick={() =>
                      run(async () => {
                        await request(
                          "/reviews/" + review.id + "/decision",
                          "POST",
                          {
                            decision,
                            comment: reason,
                            decision_id: crypto.randomUUID(),
                            expected_revision: review.data.revision,
                          },
                        );
                        setNotice(
                          decision === "approved"
                            ? "Evidence approved; Temporal will continue"
                            : "Evidence rejected",
                        );
                      })
                    }
                  >
                    {decision === "approved"
                      ? "Approve evidence and continue"
                      : "Reject evidence"}
                  </button>
                ))}
              </div>
            )}
          </section>
          <section className="panel">
            <h2>Prefilled demo form</h2>
            {proposed ? (
              <>
                <p>
                  Proposed values from result{" "}
                  <code>{proposal.data.result_id}</code> · {proposal.status}.
                  Correct a count before acceptance if needed.
                </p>
                {proposal.status === "proposed" ? (
                  <ValueEditor
                    type="table"
                    value={edited ?? proposed}
                    onChange={setEdited}
                  />
                ) : (
                  <CountsTable value={proposed} />
                )}
                <button
                  disabled={busy || proposal.status !== "proposed"}
                  onClick={() =>
                    run(async () => {
                      await request(
                        "/executions/" +
                          execution.id +
                          "/proposals/" +
                          proposal.id +
                          "/accept",
                        "POST",
                        {
                          expected_revision: data.report.data.revision,
                          decision_id: crypto.randomUUID(),
                          reason,
                          corrections: edited ? { [SLOT]: edited } : {},
                        },
                      );
                      setNotice(
                        "Accepted form values saved in the database. Reload the page to verify persistence.",
                      );
                    })
                  }
                >
                  Accept and save prefilled form
                </button>
              </>
            ) : (
              <p>
                No workflow output yet. Execute the button and approve the
                evidence to populate this form.
              </p>
            )}
            {data.accepted_form && (
              <div className="rt-field">
                <h3>Saved accepted values</h3>
                <CountsTable value={data.accepted_form.value} />
                <p>
                  Database content revision:{" "}
                  <code>{data.accepted_form.revision_id}</code>
                </p>
                <p>Report revision: {data.report.data.revision}</p>
              </div>
            )}
          </section>
          <details className="panel">
            <summary>Connection proof: saved IDs and database receipts</summary>
            <p>
              Search the execution ID in Temporal monitoring at localhost:8233.
              Each Activity receipt below was persisted by the worker, not
              generated by the browser.
            </p>
            <pre>
              {pretty({
                workflow_id: data.workflow.id,
                button_action: data.setup.data.action_id,
                binding_id: data.setup.data.binding_id,
                document_id: data.document.id,
                execution_id: execution?.id,
                review_ids: data.reviews.map((r: any) => r.id),
                proposal_id: proposal?.id,
                accepted_content_revision: data.accepted_form?.revision_id,
                activity_receipts: data.activities.map((a: any) => ({
                  id: a.id,
                  node: a.data.node_id,
                  type: a.data.type,
                  created: a.created_at,
                })),
              })}
            </pre>
          </details>
        </>
      )}
    </div>
  );
}
