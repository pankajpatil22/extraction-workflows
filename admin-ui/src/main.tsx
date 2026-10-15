import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Workflow,
  MousePointerClick,
  FileText,
  Tags,
  MessageSquare,
  ClipboardCheck,
  Activity,
  Calendar,
  FlaskConical,
  ChevronRight,
  Plus,
  RefreshCw,
  Play,
  Check,
  Upload,
  LogOut,
  Layers,
  ArrowUpRight,
  Save,
  Search,
} from "lucide-react";
import {
  request,
  setToken,
  artifact,
  pretty,
  latest,
  canEdit,
  type Catalog,
  type RecordItem,
} from "./api";
import { Designer } from "./designer";
import { DocumentWorkspace } from "./workspace";
import { CountsTable } from "./evidence";
import "./styles.css";
const ReportTemplates = React.lazy(() =>
  import("./report-templates").then((m) => ({ default: m.ReportTemplates })),
);
const ConnectionDemo = React.lazy(() =>
  import("./connection-demo").then((m) => ({ default: m.ConnectionDemo })),
);
const nav = [
  ["connection-demo", "Connection Demo", FlaskConical],
  ["configure", "Configure Button Workflow", MousePointerClick],
  ["report-templates", "Report Templates", FileText],
  ["workflows", "Workflows", Workflow],
  ["bindings", "Button Bindings", Layers],
  ["sources", "Source Rules", FileText],
  ["documents", "Documents & Labels", Tags],
  ["prompts", "Prompt Assets", MessageSquare],
  ["reviews", "Review Queue", ClipboardCheck],
  ["executions", "Executions", Activity],
  ["schedules", "Schedules", Calendar],
  ["workbench", "Professional Workbench", FlaskConical],
] as const;
const empty: Catalog = {};
function App() {
  const [tab, setTab] = useState(location.hash.slice(1) || "configure");
  const [session, setSession] = useState<any>(null);
  const [catalog, setCatalog] = useState<Catalog>(empty);
  const [message, setMessage] = useState("");
  const [failure, setFailure] = useState("");
  const [token, setBearer] = useState("");
  const [busy, setBusy] = useState(false);
  const [workflowId, setWorkflowId] = useState(
    sessionStorage.getItem("selected-workflow") || "",
  );
  const [reportId, setReportId] = useState("report-demo");
  const [executionId, setExecutionId] = useState("");
  const [actions, setActions] = useState<any[]>([]);
  const [selectedSource, setSelectedSource] = useState("");
  const notify = (s: string) => {
    setMessage(s);
    setFailure("");
  };
  const fail = (e: any) => setFailure(e.message || String(e));
  const refresh = async (id?: string) => {
    try {
      const [me, data] = await Promise.all([
        request("/session"),
        request<Catalog>("/studio/catalog"),
      ]);
      setSession(me);
      setCatalog(data);
      if (id) setWorkflowId(id);
      if (
        data.test_report?.length &&
        !data.test_report.some((r) => r.report_id === reportId)
      )
        setReportId(data.test_report[0].report_id);
      return data;
    } catch (e: any) {
      fail(e);
      if (/auth|Bearer|Invalid/i.test(e.message)) setSession(null);
      throw e;
    }
  };
  const report = catalog.test_report?.find((r) => r.report_id === reportId);
  const workflow = catalog.workflow?.find((w) => w.id === workflowId);
  const navigate = (value: string) => {
    setTab(value);
    location.hash = value;
    setFailure("");
  };
  useEffect(() => {
    refresh().catch(() => {});
  }, []);
  useEffect(() => {
    sessionStorage.setItem("selected-workflow", workflowId);
  }, [workflowId]);
  const inFlight = (catalog.execution || []).some((e) =>
    [
      "queued",
      "submitted",
      "dispatching",
      "running",
      "waiting_review",
      "cancel_requested",
      "scheduled",
    ].includes(e.status),
  );
  useEffect(() => {
    if (!inFlight) return;
    const timer = setInterval(() => refresh().catch(() => {}), 1500);
    return () => clearInterval(timer);
  }, [inFlight]);
  useEffect(() => {
    if (!report) return;
    request(
      `/reports/${report.report_id}/sections/6.1/actions` +
        (selectedSource
          ? "?selected_document_id=" + encodeURIComponent(selectedSource)
          : ""),
    )
      .then(setActions)
      .catch(fail);
  }, [
    report?.id,
    report?.data.revision,
    selectedSource,
    catalog.binding,
    catalog.fact,
    catalog.document,
  ]);
  async function run(task: () => Promise<any>) {
    setBusy(true);
    setFailure("");
    try {
      await task();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  }
  async function bootstrap(scope = "organization") {
    await request("/studio/bootstrap?configuration_scope=" + scope, "POST");
    await refresh();
    notify(
      "Starter configurations saved as drafts. Publish and activate each action explicitly.",
    );
  }
  const reviewItems = (catalog.review || []).filter((r) =>
    ["pending", "correction_requested"].includes(r.status),
  );
  if (!session)
    return (
      <div className="login">
        <div className="logo-mark">
          <Workflow />
        </div>
        <h1>FlipType Workflow Studio</h1>
        <p>
          Use a backend-issued Bearer token. Local authentication bypass is
          available only with APP_ENV=local and AUTH_ENABLED=false.
        </p>
        <label>
          Access token
          <textarea
            aria-label="Access token"
            rows={4}
            value={token}
            onChange={(e) => setBearer(e.target.value)}
            autoComplete="off"
          />
        </label>
        <button
          className="primary"
          onClick={() => {
            setToken(token.trim());
            refresh().catch(() => {});
          }}
        >
          Connect to workspace
        </button>
        {failure && (
          <p role="alert" className="error">
            {failure}
          </p>
        )}
      </div>
    );
  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div className="brand">
          <div className="logo-mark">
            <Workflow size={22} />
          </div>
          <div>
            fliptype<span>WORKFLOW STUDIO</span>
          </div>
        </div>
        <div className="workspace-label">
          {session.org} <span>workspace</span>
        </div>
        <nav>
          {nav.map(([id, label, Icon]) => (
            <button
              key={id}
              className={tab === id ? "active" : ""}
              onClick={() => navigate(id)}
            >
              <Icon size={17} />
              {label}
              {id === "reviews" && reviewItems.length > 0 && (
                <b>{reviewItems.length}</b>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <span className="status-dot" />
          Backend connected
          <small>
            {session.local_auth_disabled
              ? "Local development identity"
              : session.role}
          </small>
          <button
            onClick={() => {
              setToken("");
              setSession(null);
            }}
          >
            <LogOut size={15} />
            Clear access token
          </button>
        </div>
      </aside>
      <main>
        <header>
          <div>
            <span className="eyebrow">
              ADMINISTRATION /{" "}
              {tab === "workbench"
                ? "INTEGRATION DEMONSTRATION"
                : "CONFIGURATION"}
            </span>
            <h1>{nav.find((n) => n[0] === tab)?.[1] || "Workflow designer"}</h1>
          </div>
          <div className="button-row">
            <span className="badge provider">
              {tab === "connection-demo"
                ? "Native extraction · no AI calls"
                : `AI: ${session.ai_provider}${session.ai_provider === "mock" ? " · synthetic output" : ""}`}
            </span>
            <button onClick={() => refresh().catch(() => {})}>
              <RefreshCw size={15} />
              Refresh
            </button>
          </div>
        </header>
        {session.local_auth_disabled && (
          <div className="local-banner">
            Local development · fixed demo administrator. Tenant ownership
            checks remain active.
          </div>
        )}
        {message && (
          <div className="notice" role="status">
            <Check size={16} />
            {message}
            <button aria-label="Dismiss notice" onClick={() => setMessage("")}>
              ×
            </button>
          </div>
        )}
        {failure && (
          <div className="error" role="alert">
            {failure}
          </div>
        )}
        {["configure", "bindings"].includes(tab) && (
          <Configure
            catalog={catalog}
            session={session}
            busy={busy}
            onRun={run}
            onRefresh={refresh}
            notify={notify}
            onDesign={(id: string) => {
              setWorkflowId(id);
              navigate("designer");
            }}
            onExecute={(id: string) => {
              setExecutionId(id);
              navigate("executions");
            }}
            report={report}
            effectiveActions={actions}
            onBootstrap={bootstrap}
            onOutputMapping={() => {
              sessionStorage.setItem(
                "report-template-tab",
                "Workflow Output Mappings",
              );
              navigate("report-templates");
            }}
          />
        )}
        {tab === "workflows" && (
          <>
            <div className="section-heading">
              <p>Saved configurations and immutable published versions.</p>
              {canEdit(session.role) && (
                <button
                  onClick={() => navigate("configure")}
                  className="primary"
                >
                  <Plus size={15} />
                  Configure a button workflow
                </button>
              )}
            </div>
            <div className="card-grid">
              {(catalog.workflow || []).map((w) => (
                <button
                  className="workflow-card"
                  key={w.id}
                  onClick={() => {
                    setWorkflowId(w.id);
                    navigate("designer");
                  }}
                >
                  <div>
                    <Workflow size={23} />
                    <span className={"badge " + w.status}>{w.status}</span>
                  </div>
                  <h3>{w.data.name}</h3>
                  <p>
                    {w.data.activities?.length || 0} nodes · Version {w.version}
                  </p>
                  <small>
                    {w.data.input_contract || "Legacy inputs"} →{" "}
                    {w.data.output_contract || "Legacy outputs"}
                  </small>
                  <span className="card-link">
                    Open designer <ArrowUpRight size={15} />
                  </span>
                </button>
              ))}
            </div>
          </>
        )}
        {tab === "designer" &&
          (workflow ? (
            <Designer
              workflow={workflow}
              catalog={catalog}
              onChanged={refresh}
              notify={notify}
            />
          ) : (
            <Empty text="Select a saved workflow to open its designer." />
          ))}
        {tab === "connection-demo" && (
          <React.Suspense fallback={<div>Loading connection demo…</div>}>
            <ConnectionDemo admin={canEdit(session.role)} />
          </React.Suspense>
        )}
        {tab === "report-templates" && (
          <React.Suspense
            fallback={<div className="panel">Loading report templates…</div>}
          >
            <ReportTemplates
              admin={canEdit(session.role)}
              catalog={catalog}
              report={report}
              refresh={refresh}
              notify={notify}
            />
          </React.Suspense>
        )}
        {tab === "sources" && (
          <SourceRules
            catalog={catalog}
            admin={canEdit(session.role)}
            onRun={run}
            refresh={refresh}
            notify={notify}
          />
        )}
        {tab === "documents" && (
          <DocumentWorkspace
            catalog={catalog}
            report={report}
            onRun={run}
            refresh={refresh}
            notify={notify}
            onExecution={(id: string) => {
              setExecutionId(id);
              navigate("executions");
            }}
            admin={canEdit(session.role)}
          />
        )}
        {tab === "prompts" && (
          <Prompts
            catalog={catalog}
            report={report}
            admin={canEdit(session.role)}
            onRun={run}
            refresh={refresh}
            notify={notify}
          />
        )}
        {tab === "reviews" && (
          <Reviews
            items={catalog.review || []}
            onRun={run}
            refresh={refresh}
            notify={notify}
          />
        )}
        {tab === "executions" && (
          <Executions
            catalog={catalog}
            selectedId={executionId}
            select={setExecutionId}
            onRun={run}
            refresh={refresh}
            onReview={() => navigate("reviews")}
          />
        )}
        {tab === "schedules" && (
          <Schedules
            catalog={catalog}
            report={report}
            onRun={run}
            refresh={refresh}
            admin={canEdit(session.role)}
          />
        )}
        {tab === "workbench" && (
          <>
            <div className="demo-banner">
              <FlaskConical size={20} />
              <div>
                <strong>Standalone integration demonstration</strong>
                <p>
                  This test report store represents FlipType’s save boundary. It
                  does not modify a live FlipType report.
                </p>
              </div>
            </div>
            <div className="workbench-grid">
              <section className="panel">
                <h2>Report Writer · Section 6.1</h2>
                <label>
                  Test report
                  <select
                    aria-label="Test report"
                    value={reportId}
                    onChange={(e) => {
                      setReportId(e.target.value);
                      setSelectedSource("");
                    }}
                  >
                    {catalog.test_report?.map((r) => (
                      <option key={r.id} value={r.report_id}>
                        {r.data.title} · revision {r.data.revision}
                      </option>
                    ))}
                  </select>
                </label>
                {!report && (
                  <button
                    onClick={() =>
                      run(async () => {
                        await request("/integration/test-reports", "POST", {
                          report_id: "report-demo",
                          project_id: "project-demo",
                          title: "Synthetic Section 6.1 test report",
                        });
                        await refresh();
                      })
                    }
                  >
                    Create authorized demo report
                  </button>
                )}
                {report && (
                  <>
                    <UploadSource
                      report={report}
                      catalog={catalog}
                      onRun={run}
                      refresh={refresh}
                    />
                    <label>
                      Selected Radius Report
                      <select
                        aria-label="Selected source"
                        value={selectedSource}
                        onChange={(e) => setSelectedSource(e.target.value)}
                      >
                        <option value="">
                          Resolve from permitted current sources
                        </option>
                        {catalog.document
                          ?.filter(
                            (d) =>
                              d.report_id === reportId &&
                              d.status !== "superseded" &&
                              d.data.classification === "radius_report" &&
                              d.data.purpose !== "reference",
                          )
                          .map((d) => (
                            <option key={d.id} value={d.id}>
                              {d.data.filename || d.key} · v{d.version}
                            </option>
                          ))}
                      </select>
                    </label>
                    <div className="action-list">
                      {actions.map((item) => (
                        <div className="action-card" key={item.action.id}>
                          <div>
                            <h3>{item.action.data.display_name}</h3>
                            <span
                              className={
                                "badge " + (item.ready ? "approved" : "pending")
                              }
                            >
                              {item.ready ? "Ready" : "Needs attention"}
                            </span>
                          </div>
                          <small>
                            {item.action.data.action_id} · binding r
                            {item.binding?.version || "—"}
                          </small>
                          {item.disabled_reasons?.map((s: string) => (
                            <p key={s} className="hint">
                              {s}
                            </p>
                          ))}
                          <button
                            className="primary"
                            disabled={!item.ready || busy}
                            onClick={() =>
                              run(async () => {
                                const e = await request(
                                  `/reports/${report.report_id}/sections/6.1/actions/${item.action.data.action_id}/execute`,
                                  "POST",
                                  {
                                    project_id: report.project_id,
                                    report_id: report.report_id,
                                    inputs:
                                      selectedSource &&
                                      item.binding?.data.source_rule_id
                                        ? { document_id: selectedSource }
                                        : {},
                                    expected_report_revision:
                                      report.data.revision,
                                  },
                                  { "Idempotency-Key": crypto.randomUUID() },
                                );
                                setExecutionId(e.id);
                                await refresh();
                                notify("Real Temporal execution requested");
                                navigate("executions");
                              })
                            }
                          >
                            <Play size={15} />
                            Run {item.action.data.display_name}
                          </button>
                        </div>
                      ))}
                    </div>
                    <button onClick={() => navigate("reviews")}>
                      <ClipboardCheck size={15} />
                      Open evidence review
                    </button>
                  </>
                )}
              </section>
              <section className="panel">
                <h2>Accepted test-report content</h2>
                {report ? (
                  <>
                    <span className="badge">
                      Revision {report.data.revision}
                    </span>
                    <pre className="report-content">
                      {pretty(report.data.sections)}
                    </pre>
                    <label>
                      Report notes
                      <textarea
                        value={report.data.notes || ""}
                        onChange={(e) =>
                          setCatalog((old) => ({
                            ...old,
                            test_report: old.test_report.map((r) =>
                              r.id === report.id
                                ? {
                                    ...r,
                                    data: { ...r.data, notes: e.target.value },
                                  }
                                : r,
                            ),
                          }))
                        }
                      />
                    </label>
                    <button
                      onClick={() =>
                        run(async () => {
                          await request(
                            "/integration/test-reports/" + report.report_id,
                            "PATCH",
                            {
                              expected_revision: report.data.revision,
                              notes: report.data.notes || "",
                            },
                          );
                          await refresh();
                          notify(
                            "Test report revised. In-flight results retain their original expected revision.",
                          );
                        })
                      }
                    >
                      Save report edit / increment revision
                    </button>
                  </>
                ) : (
                  <Empty text="Create or select an authorized test report." />
                )}
              </section>
            </div>
            <ResultList
              catalog={catalog}
              report={report}
              onRun={run}
              refresh={refresh}
              notify={notify}
            />
          </>
        )}
      </main>
    </div>
  );
}
export function Empty({ text }: { text: string }) {
  return (
    <div className="empty">
      <Layers size={30} />
      <p>{text}</p>
    </div>
  );
}
function SelectRecords({
  label,
  value,
  set,
  records,
  placeholder = "Select a saved version",
}: {
  label: string;
  value: string;
  set: (v: string) => void;
  records: RecordItem[];
  placeholder?: string;
}) {
  return (
    <label>
      {label}
      <select value={value} onChange={(e) => set(e.target.value)}>
        <option value="">{placeholder}</option>
        {records.map((r) => (
          <option key={r.id} value={r.id}>
            {r.data.display_name || r.data.name || r.key} · v{r.version} ·{" "}
            {r.status}
            {r.organization_id === "__global__" ? " · global" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}
function Configure({
  catalog,
  session,
  busy,
  onRun,
  onRefresh,
  notify,
  onDesign,
  onExecute,
  report,
  effectiveActions,
  onBootstrap,
  onOutputMapping,
}: any) {
  const [actionId, setActionId] = useState(
    sessionStorage.getItem("selected-action") || "radius.extract_counts",
  );
  const [workflowId, setWorkflowId] = useState("");
  const [ruleId, setRuleId] = useState("");
  const [outputMapping, setOutputMapping] = useState<string | undefined>(
    undefined,
  );
  const [scope, setScope] = useState("organization");
  const [template, setTemplate] = useState("v1");
  const [search, setSearch] = useState("");
  const [testDocument, setTestDocument] = useState("");
  const [testExec, setTestExec] = useState("");
  const [prerequisites, setPrerequisites] = useState("[]");
  const actions = latest(catalog.action || []).filter((a) =>
    a.data.display_name.toLowerCase().includes(search.toLowerCase()),
  );
  const action =
    actions.find((a) => a.data.action_id === actionId) || actions[0];
  useEffect(() => {
    setPrerequisites(
      pretty(
        action?.data.result_handler_key === "section61_factual_discussion"
          ? [
              { kind: "approved_label", key: "radius.database_counts" },
              { kind: "accepted_action", key: "radius.extract_counts" },
            ]
          : [],
      ),
    );
  }, [action?.id]);
  const effective = effectiveActions?.find(
    (a: any) => a.action.data.action_id === action?.data.action_id,
  );
  const compatible = (catalog.workflow || []).filter(
    (w: RecordItem) =>
      w.data.input_contract === action?.data.input_contract &&
      w.data.output_contract === action?.data.output_contract &&
      (scope !== "global" || w.organization_id === "__global__"),
  );
  const workflow =
    compatible.find((w: RecordItem) => w.id === workflowId) || compatible[0];
  const bindings = (catalog.binding || []).filter(
    (b: RecordItem) =>
      b.data.action_id === action?.data.action_id &&
      b.data.template_version === template &&
      b.organization_id === (scope === "global" ? "__global__" : session.org),
  );
  const binding = bindings.sort(
    (a: RecordItem, b: RecordItem) => b.version - a.version,
  )[0];
  const sourceRules = (catalog.source_rule || []).filter(
    (r: RecordItem) => scope !== "global" || r.organization_id === "__global__",
  );
  const rule = ruleId || sourceRules[0]?.id || "";
  if (!canEdit(session.role))
    return (
      <Empty text="Only internal platform administrators can configure and activate workflows." />
    );
  async function create() {
    if (!action) return;
    const key =
      action.data.action_id.replaceAll(".", "-") +
      "-" +
      crypto.randomUUID().slice(0, 6);
    const terminal =
      action.data.result_handler_key === "section61_database_counts"
        ? "output.save_facts"
        : "output.save_result";
    const w = await request("/workflows", "POST", {
      key,
      version: 1,
      configuration_scope: scope,
      data: {
        schema_version: 2,
        workflow_key: key,
        name: "New " + action.data.display_name,
        version: 1,
        input_contract: action.data.input_contract,
        output_contract: action.data.output_contract,
        input_schema: {
          type: "object",
          properties: { document_id: { type: "string" } },
          additionalProperties: false,
        },
        activities: [
          {
            id: "save",
            type: terminal,
            version: "1.0.0",
            inputs: {},
            config: {},
          },
        ],
        connections: [],
        outputs: { result_id: "steps.save.result_id" },
      },
    });
    await onRefresh();
    onDesign(w.id);
  }
  return (
    <>
      <div className="intro">
        <div>
          <h2>Connect a report button to a reviewed workflow</h2>
          <p>
            Choose a registered action, configure its plan, test with evidence,
            then activate a published version.
          </p>
        </div>
        <button onClick={() => onRun(() => onBootstrap(scope))}>
          <Plus size={15} />
          Load Section 6.1 example
        </button>
      </div>
      <div className="steps">
        <span className="selected">1 · Target action</span>
        <ChevronRight />
        <span>2 · Configure plan</span>
        <ChevronRight />
        <span>3 · Test evidence</span>
        <ChevronRight />
        <span>4 · Activate binding</span>
      </div>
      <div className="configure-grid">
        <section className="panel">
          <span className="eyebrow">TARGET</span>
          <h2>Which button are we configuring?</h2>
          <label>
            Search registered actions
            <div className="search">
              <Search size={15} />
              <input
                aria-label="Search actions"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by button name"
              />
            </div>
          </label>
          <label>
            Application
            <select
              value={action?.data.application_key || ""}
              onChange={(e) => {
                const a = actions.find(
                  (a) => a.data.application_key === e.target.value,
                );
                if (a) setActionId(a.data.action_id);
              }}
            >
              {[...new Set(actions.map((a) => a.data.application_key))].map(
                (app) => (
                  <option key={app} value={app}>
                    {app}
                  </option>
                ),
              )}
            </select>
          </label>
          <label>
            Assignment scope
            <select
              value={scope}
              onChange={(e) => {
                setScope(e.target.value);
                setWorkflowId("");
              }}
            >
              <option value="organization">Organization: {session.org}</option>
              <option value="global">
                Global default (published global configuration)
              </option>
            </select>
          </label>
          <label>
            Report type / template
            <select
              value={template}
              onChange={(e) => setTemplate(e.target.value)}
            >
              <option value="v1">Phase I ESA · template v1</option>
              <option value="*">Phase I ESA · all template versions</option>
            </select>
          </label>
          <label>
            Section
            <select
              value={action?.data.section_id || ""}
              onChange={(e) => {
                const a = actions.find(
                  (a) => a.data.section_id === e.target.value,
                );
                if (a) setActionId(a.data.action_id);
              }}
            >
              {[...new Set(actions.map((a) => a.data.section_id))].map(
                (section) => (
                  <option key={section} value={section}>
                    {section}
                  </option>
                ),
              )}
            </select>
          </label>
          <label>
            Registered button
            <select
              aria-label="Registered button"
              value={action?.data.action_id || ""}
              onChange={(e) => {
                setActionId(e.target.value);
                sessionStorage.setItem("selected-action", e.target.value);
                setWorkflowId("");
              }}
            >
              {actions.map((a) => (
                <option key={a.id} value={a.data.action_id}>
                  {a.data.display_name}
                </option>
              ))}
            </select>
          </label>
          {action && (
            <div className="contract-card">
              <small>STABLE ACTION ID</small>
              <code>{action.data.action_id}</code>
              <small>INPUT CONTRACT</small>
              <code>{action.data.input_contract}</code>
              <small>OUTPUT CONTRACT</small>
              <code>{action.data.output_contract}</code>
            </div>
          )}
        </section>
        <div>
          <section className="panel">
            <span className="eyebrow">WORKFLOW</span>
            <h2>Choose a compatible configuration</h2>
            <SelectRecords
              label="Workflow version"
              value={workflow?.id || ""}
              set={setWorkflowId}
              records={compatible}
            />
            <div className="button-row">
              <button
                className="primary"
                disabled={!workflow}
                onClick={() => onDesign(workflow.id)}
              >
                <Workflow size={16} />
                Open workflow designer
              </button>
              <button onClick={() => onRun(create)} disabled={!action}>
                <Plus size={15} />
                New draft
              </button>
              {workflow && (
                <button
                  onClick={() =>
                    onRun(async () => {
                      const w = await request(
                        "/workflows/" + workflow.id + "/duplicate",
                        "POST",
                      );
                      await onRefresh();
                      onDesign(w.id);
                    })
                  }
                >
                  Duplicate into draft
                </button>
              )}
            </div>
            <p className="hint">
              Drafts can be incomplete. Publication validates registered
              implementations, typed mappings and configuration.
            </p>
          </section>
          <section className="panel">
            <span className="eyebrow">SOURCES & TESTING</span>
            <h2>Verify before activation</h2>
            {action?.data.result_handler_key === "section61_database_counts" ? (
              <SelectRecords
                label="Source selection rule"
                value={rule}
                set={setRuleId}
                records={sourceRules}
              />
            ) : (
              <p>
                This action reuses approved labeled evidence. It does not
                re-extract a source document.
              </p>
            )}
            <label>
              Prerequisites (restricted conditions)
              <textarea
                aria-label="Binding prerequisites"
                className="code"
                rows={5}
                value={prerequisites}
                onChange={(e) => setPrerequisites(e.target.value)}
              />
            </label>
            <small>
              Supported kinds: approved_label, document_available,
              accepted_action. Each condition declares a key; arbitrary
              expressions are rejected.
            </small>
            <label>
              Explicit sample document
              <select
                value={testDocument}
                onChange={(e) => setTestDocument(e.target.value)}
              >
                <option value="">Resolve permitted test-report source</option>
                {catalog.document
                  ?.filter(
                    (d: RecordItem) =>
                      d.report_id === report?.report_id &&
                      d.status !== "superseded",
                  )
                  .map((d: RecordItem) => (
                    <option value={d.id} key={d.id}>
                      {d.data.filename || d.key}
                    </option>
                  ))}
              </select>
            </label>
            <p className="hint">
              Test report:{" "}
              {report?.data.title ||
                "Create an authorized report in the Professional Workbench"}
              . A test never writes to a live FlipType report.
            </p>
            <button
              disabled={!workflow || !report || busy}
              onClick={() =>
                onRun(async () => {
                  const e = await request(
                    "/workflows/" + workflow.id + "/test",
                    "POST",
                    {
                      report_id: report.report_id,
                      project_id: report.project_id,
                      action_id: action.data.action_id,
                      expected_report_revision: report.data.revision,
                      source_rule_id:
                        action.data.result_handler_key ===
                        "section61_database_counts"
                          ? rule
                          : null,
                      inputs:
                        testDocument &&
                        action.data.result_handler_key ===
                          "section61_database_counts"
                          ? { document_id: testDocument }
                          : {},
                    },
                    { "Idempotency-Key": crypto.randomUUID() },
                  );
                  setTestExec(e.id);
                  await onRefresh();
                  onExecute(e.id);
                })
              }
            >
              <FlaskConical size={15} />
              Run explicit test
            </button>
            {testExec && <small>Test execution: {testExec}</small>}
          </section>
          <section className="panel activation">
            <span className="eyebrow">ACTIVATION</span>
            <h2>Publish is separate from activating a button</h2>
            <button onClick={onOutputMapping}>Output Mapping</button>
            <label>
              Published output mapping
              <select
                aria-label="Published output mapping"
                value={outputMapping ?? binding?.data.output_mapping_id ?? ""}
                onChange={(e) => setOutputMapping(e.target.value)}
              >
                <option value="">Legacy host result handler</option>
                {(catalog.output_mapping || [])
                  .filter(
                    (m: RecordItem) =>
                      m.data.workflow_id === workflow?.id &&
                      m.data.action_id === action?.data.action_id,
                  )
                  .map((m: RecordItem) => (
                    <option key={m.id} value={m.id}>
                      {m.key} · v{m.version} · {m.data.mode}
                    </option>
                  ))}
              </select>
            </label>
            <p>
              Current {scope === "global" ? "global" : "organization"} binding:{" "}
              {binding
                ? "revision " +
                  binding.version +
                  " → workflow v" +
                  binding.data.workflow_version
                : "not configured"}
            </p>
            <p>
              Effective for {report?.data.title || "selected report"}:{" "}
              {effective?.binding
                ? "revision " +
                  effective.binding.version +
                  " · " +
                  (effective.binding.organization_id === "__global__"
                    ? "global default"
                    : "organization override")
                : "no applicable binding"}
            </p>
            <p className="hint">
              Organization bindings override global defaults. Select an older
              published version here to roll back; in-flight plans stay pinned.
            </p>
            <button
              className="primary"
              disabled={!workflow || workflow.status !== "published" || busy}
              onClick={() =>
                onRun(async () => {
                  await request("/section-bindings", "POST", {
                    application_key: "fliptype",
                    report_type: action.data.report_type,
                    section_id: action.data.section_id,
                    action_id: action.data.action_id,
                    button_label: action.data.display_name,
                    workflow_id: workflow.id,
                    configuration_scope: scope,
                    template_version: template,
                    expected_revision: binding?.version || 0,
                    source_rule_id:
                      action.data.result_handler_key ===
                      "section61_database_counts"
                        ? rule
                        : null,
                    input_mappings:
                      action.data.result_handler_key ===
                      "section61_database_counts"
                        ? { document_id: "selected_document_id" }
                        : {},
                    prerequisites: JSON.parse(prerequisites),
                    review_required: true,
                    output_mapping_id:
                      outputMapping ?? binding?.data.output_mapping_id ?? null,
                    enabled: true,
                  });
                  await onRefresh();
                  notify(
                    "New binding revision activated. Published schedules and existing executions remain pinned.",
                  );
                })
              }
            >
              <Check size={16} />
              Activate button binding
            </button>
            {workflow?.status !== "published" && (
              <small>Publish this workflow in the designer first.</small>
            )}
          </section>
        </div>
      </div>
    </>
  );
}
function UploadSource({ report, catalog, onRun, refresh }: any) {
  return (
    <div className="upload-box">
      <label>
        <Upload size={17} />
        Upload Radius Report
        <input
          aria-label="Upload Radius Report"
          type="file"
          accept=".pdf"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (!file) return;
            onRun(async () => {
              const body = new FormData();
              body.append("file", file);
              body.append("project_id", report.project_id);
              body.append("report_id", report.report_id);
              body.append("classification", "radius_report");
              body.append("purpose", "evidence");
              await request("/documents/upload", "POST", body);
              await refresh();
            });
            e.target.value = "";
          }}
        />
      </label>
      <button
        onClick={() =>
          onRun(async () => {
            const url = await artifact("/integration/fixtures/radius.pdf");
            const blob = await fetch(url).then((r) => r.blob());
            URL.revokeObjectURL(url);
            const body = new FormData();
            body.append(
              "file",
              new File([blob], "synthetic_radius.pdf", {
                type: "application/pdf",
              }),
            );
            body.append("project_id", report.project_id);
            body.append("report_id", report.report_id);
            body.append("classification", "radius_report");
            body.append("purpose", "evidence");
            await request("/documents/upload", "POST", body);
            await refresh();
          })
        }
      >
        Use marked synthetic PDF
      </button>
      <small>
        {catalog.document?.filter(
          (d: RecordItem) => d.report_id === report.report_id,
        ).length || 0}{" "}
        authorized sources
      </small>
    </div>
  );
}
function ResultList({ catalog, report, onRun, refresh, notify }: any) {
  return (
    <section className="panel">
      <h2>Proposed results · generation ≠ acceptance ≠ application</h2>
      {catalog.result
        ?.filter(
          (r: RecordItem) =>
            r.report_id === report?.report_id && r.data.output_contract,
        )
        .map((r: RecordItem) => (
          <article className="proposal" key={r.id}>
            <div className="section-heading">
              <h3>{r.data.action_id}</h3>
              <span className={"badge " + r.status}>{r.status}</span>
              {r.data.stale && (
                <span className="badge failed">Stale evidence</span>
              )}
            </div>
            <small>
              {r.data.output_contract} · expected report revision{" "}
              {r.data.expected_report_revision} ·{" "}
              {r.data.test_execution ? "test execution" : "action execution"}
            </small>
            {r.data.output.counts ? (
              <CountsTable value={r.data.output.counts} />
            ) : (
              <pre>{r.data.output.narrative || pretty(r.data.output)}</pre>
            )}
            <details>
              <summary>Evidence / pinned source snapshot</summary>
              <pre>
                {pretty({
                  evidence_ids: r.data.input_fact_ids,
                  sources: r.data.source_snapshot,
                  binding_revision: r.data.binding_revision,
                  review_state:
                    r.data.review_state || r.data.professional_review_required,
                })}
              </pre>
            </details>
            {r.status !== "applied" && (
              <button
                className="primary"
                onClick={() =>
                  onRun(async () => {
                    const a = await request(
                      "/results/" + r.id + "/accept",
                      "POST",
                      {
                        expected_report_revision:
                          r.data.expected_report_revision,
                      },
                    );
                    await request("/acceptances/" + a.id + "/apply", "POST");
                    await refresh();
                    notify(
                      "Professional acceptance recorded and applied through the revision-checked test-report adapter",
                    );
                  })
                }
              >
                <Check size={15} />
                Accept into test report
              </button>
            )}
          </article>
        ))}
    </section>
  );
}
function Reviews({ items, onRun, refresh, notify }: any) {
  const [selected, setSelected] = useState<any>(null);
  const [corrections, setCorrections] = useState("{}");
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [decisionIds] = useState(() => new Map<string, string>());
  async function open(id: string) {
    try {
      setSelected(await request("/reviews/" + id));
      setCorrections("{}");
      setComment("");
      setError("");
    } catch (e: any) {
      setError(e.message);
    }
  }
  async function decide(decision: string) {
    const changes = JSON.parse(corrections);
    const content = {
      decision,
      comment,
      corrections: changes,
      expected_revision: selected.data.revision,
    };
    const key = selected.id + JSON.stringify(content);
    if (!decisionIds.has(key)) decisionIds.set(key, crypto.randomUUID());
    await request(
      "/reviews/" + selected.id + "/decision",
      "POST",
      selected.data.protocol === 2
        ? { ...content, decision_id: decisionIds.get(key) }
        : { decision, comment },
    );
    await refresh();
    setSelected(await request("/reviews/" + selected.id));
    notify(
      "Review decision committed; the durable outbox will resume Temporal",
    );
  }
  return (
    <div className="split">
      <section className="panel">
        <h2>Professional evidence review</h2>
        {items.length === 0 && (
          <Empty text="No review requests yet. Run an extraction action." />
        )}
        {items.map((r: RecordItem) => (
          <button
            className={"list-row " + (selected?.id === r.id ? "selected" : "")}
            key={r.id}
            onClick={() => open(r.id)}
          >
            <span>
              <strong>Evidence review</strong>
              <small>
                {r.report_id} · {r.created_at}
              </small>
            </span>
            <span className={"badge " + r.status}>{r.status}</span>
          </button>
        ))}
      </section>
      <section className="panel">
        {selected ? (
          <>
            <h2>Review source-backed candidate values</h2>
            <span className={"badge " + selected.status}>
              {selected.status}
            </span>
            <small>
              Expected evidence revision {selected.data.revision || "legacy"}
            </small>
            {selected.facts.map((f: RecordItem) => (
              <div className="evidence-card" key={f.id}>
                <h3>
                  {f.data.filename || "Source document"} · document v
                  {f.data.document_version || 1}
                </h3>
                <small>
                  {f.id} · {pretty(f.data.location)}
                </small>
                <h4>Candidate value</h4>
                {f.data.value?.rows ? (
                  <CountsTable value={f.data.value} />
                ) : (
                  <pre>{pretty(f.data.value)}</pre>
                )}
                <h4>Exact supporting evidence</h4>
                <blockquote>{f.data.evidence}</blockquote>
              </div>
            ))}
            <label>
              Explanation
              <textarea
                aria-label="Review explanation"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="Explain corrections or rejection"
              />
            </label>
            <label>
              Corrections (fact ID → replacement typed value)
              <textarea
                aria-label="Review corrections"
                className="code"
                value={corrections}
                onChange={(e) => setCorrections(e.target.value)}
                rows={5}
              />
            </label>
            <p className="hint">
              Corrections create new fact revisions. Original source extractions
              are preserved. Reload if a decision is outdated.
            </p>
            {["pending", "correction_requested"].includes(selected.status) && (
              <div className="button-row">
                <button
                  className="primary"
                  onClick={() => onRun(() => decide("approved"))}
                >
                  Approve evidence
                </button>
                <button
                  onClick={() => onRun(() => decide("correction_requested"))}
                >
                  Request correction
                </button>
                <button
                  className="danger"
                  onClick={() => onRun(() => decide("rejected"))}
                >
                  Reject
                </button>
              </div>
            )}
          </>
        ) : (
          <Empty text="Choose a review to inspect source evidence before deciding." />
        )}
        {error && <p className="error">{error}</p>}
      </section>
    </div>
  );
}
function Executions({
  catalog,
  selectedId,
  select,
  onRun,
  refresh,
  onReview,
}: any) {
  const selected =
    catalog.execution?.find((e: RecordItem) => e.id === selectedId) ||
    catalog.execution?.[0];
  const [evidence, setEvidence] = useState<any>([]);
  useEffect(() => {
    if (selected?.id)
      request("/executions/" + selected.id + "/evidence")
        .then(setEvidence)
        .catch(() => setEvidence([]));
  }, [selected?.id, selected?.status]);
  const activities = (catalog.result || []).filter(
    (r: RecordItem) => r.data.execution_id === selected?.id,
  );
  return (
    <div className="split">
      <section className="panel">
        <h2>Real Temporal executions</h2>
        {catalog.execution?.map((e: RecordItem) => (
          <button
            className={"list-row " + (selected?.id === e.id ? "selected" : "")}
            key={e.id}
            onClick={() => select(e.id)}
          >
            <span>
              <strong>
                {e.data.action_id || e.data.plan?.name || "Workflow"}
              </strong>
              <small>
                {e.report_id} · {e.data.test_execution ? "TEST · " : ""}
                {e.id.slice(0, 8)}
              </small>
            </span>
            <span className={"badge " + e.status}>{e.status}</span>
          </button>
        ))}
      </section>
      <section className="panel">
        {selected ? (
          <>
            <h2>{selected.data.plan?.name}</h2>
            <span className={"badge " + selected.status}>
              {selected.status}
            </span>
            <small>Execution {selected.id}</small>
            <p>Current step: {selected.data.current_node || selected.status}</p>
            <ol className="execution-steps">
              {selected.data.plan?.activities?.map((n: any) => (
                <li key={n.id}>
                  <strong>{n.id}</strong>
                  <span>
                    {n.type} @ {n.version}
                  </span>
                  {selected.data.current_node === n.id && (
                    <span className="badge">current</span>
                  )}
                </li>
              ))}
            </ol>
            {selected.status === "waiting_review" && (
              <button className="primary" onClick={onReview}>
                Review extracted evidence
              </button>
            )}
            {!["completed", "failed", "cancelled"].includes(
              selected.status,
            ) && (
              <button
                className="danger"
                onClick={() =>
                  onRun(async () => {
                    await request(
                      "/executions/" + selected.id + "/cancel",
                      "POST",
                    );
                    await refresh();
                  })
                }
              >
                Cancel execution
              </button>
            )}
            {selected.data.error && (
              <div className="error">
                {selected.data.error}
                {selected.data.last_error && (
                  <p>
                    Node {selected.data.last_error.node_id}:{" "}
                    {selected.data.last_error.message}
                  </p>
                )}
              </div>
            )}
            <details open>
              <summary>Pinned binding / source / report revision</summary>
              <pre>
                {pretty({
                  binding_id: selected.data.binding_id,
                  binding_revision: selected.data.binding_revision,
                  source_snapshot: selected.data.source_snapshot,
                  expected_report_revision: selected.data.report_revision,
                  outputs: selected.data.outputs,
                })}
              </pre>
            </details>
            <h3>Frozen GPT/evidence inputs</h3>
            {evidence.map((e: RecordItem) => (
              <pre key={e.id}>{pretty(e.data)}</pre>
            ))}
            <h3>Proposed output</h3>
            {activities.map((r: RecordItem) => (
              <pre key={r.id}>{pretty(r.data.output)}</pre>
            ))}
            <p className="hint">
              Processing happens in Temporal workers. This view polls actual
              backend state and does not invent progress percentages.
            </p>
          </>
        ) : (
          <Empty text="No executions yet." />
        )}
      </section>
    </div>
  );
}
function SourceRules({ catalog, admin, onRun, refresh, notify }: any) {
  const [classification, setClassification] = useState("radius_report");
  const [key, setKey] = useState("current-radius-report");
  const [required, setRequired] = useState(true);
  const [formats, setFormats] = useState("pdf");
  const [headers, setHeaders] = useState(
    "Database | 0-1/8 mile | 1/8-1/4 mile",
  );
  const [schemaKey, setSchemaKey] = useState("radius-pipe-table");
  return (
    <div className="split">
      <section className="panel">
        <h2>Document source selection rules</h2>
        <p>
          Classification identifies a document’s role. Factual labels identify
          evidence values.
        </p>
        <label>
          Rule key
          <input value={key} onChange={(e) => setKey(e.target.value)} />
        </label>
        <label>
          Document classification
          <select
            value={classification}
            onChange={(e) => setClassification(e.target.value)}
          >
            {catalog.document_classification?.map((c: RecordItem) => (
              <option key={c.id} value={c.key}>
                {c.data.display_name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Allowed formats (comma separated)
          <input value={formats} onChange={(e) => setFormats(e.target.value)} />
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={required}
            onChange={(e) => setRequired(e.target.checked)}
          />
          Required evidence source
        </label>
        <p className="hint">
          Only current, authorized evidence is eligible. Reference-only material
          is excluded; multiple candidates require explicit selection.
        </p>
        <button
          disabled={!admin}
          onClick={() =>
            onRun(async () => {
              const version =
                Math.max(
                  0,
                  ...(catalog.source_rule || [])
                    .filter((r: RecordItem) => r.key === key)
                    .map((r: RecordItem) => r.version),
                ) + 1;
              await request("/source-rules", "POST", {
                key,
                version,
                data: {
                  classification,
                  allowed_formats: formats.split(",").map((x) => x.trim()),
                  required,
                  purpose: "evidence",
                  version_policy: "current_only",
                },
              });
              await refresh();
              notify("New immutable source-rule version saved");
            })
          }
        >
          <Save size={15} />
          Save source-rule version
        </button>
        {catalog.source_rule?.map((r: RecordItem) => (
          <details key={r.id}>
            <summary>
              {r.key} · v{r.version}
            </summary>
            <pre>{pretty(r.data)}</pre>
          </details>
        ))}
      </section>
      <section className="panel">
        <h2>Reusable table extraction</h2>
        <p>
          This config describes headings in future files. Manual page
          annotations never become universal extraction rules.
        </p>
        <label>
          Schema key
          <input
            value={schemaKey}
            onChange={(e) => setSchemaKey(e.target.value)}
          />
        </label>
        <label>
          Exact headings, separated by |
          <input value={headers} onChange={(e) => setHeaders(e.target.value)} />
        </label>
        <button
          disabled={!admin}
          onClick={() =>
            onRun(async () => {
              let version =
                Math.max(
                  0,
                  ...(catalog.extraction_schema || [])
                    .filter((r: RecordItem) => r.key === schemaKey)
                    .map((r: RecordItem) => r.version),
                ) + 1;
              await request("/extraction-schemas", "POST", {
                key: schemaKey,
                version,
                data: {
                  field: "database_counts",
                  headers: headers.split("|").map((s) => s.trim()),
                  delimiter: "|",
                },
              });
              await refresh();
              notify(
                "Extraction schema version saved; select it in an extract_table node",
              );
            })
          }
        >
          Save extraction-schema version
        </button>
        {catalog.extraction_schema?.map((r: RecordItem) => (
          <details key={r.id}>
            <summary>
              {r.key} · v{r.version}
            </summary>
            <pre>{pretty(r.data)}</pre>
          </details>
        ))}
      </section>
    </div>
  );
}
function Prompts({ catalog, report, admin, onRun, refresh, notify }: any) {
  const [id, setId] = useState("");
  const chosen =
    catalog.prompt?.find((p: RecordItem) => p.id === id) || catalog.prompt?.[0];
  const [data, setData] = useState<any>(null);
  const [outputSchema, setOutputSchema] = useState("");
  const [preview, setPreview] = useState<any>(null);
  useEffect(() => {
    if (chosen) {
      setData(structuredClone(chosen.data));
      setOutputSchema(pretty(chosen.data.output_schema));
    }
  }, [chosen?.id]);
  if (!chosen || !data)
    return (
      <Empty text="Load the Section 6.1 starter configuration to create an editable prompt asset." />
    );
  return (
    <div className="split">
      <section className="panel">
        <h2>Versioned prompt editor</h2>
        <SelectRecords
          label="Prompt version"
          value={chosen.id}
          set={setId}
          records={catalog.prompt || []}
        />
        <span className={"badge " + chosen.status}>{chosen.status}</span>
        <label>
          System instructions
          <textarea
            value={data.system_instructions}
            onChange={(e) =>
              setData({ ...data, system_instructions: e.target.value })
            }
          />
        </label>
        <label>
          Insert declared label
          <select
            value=""
            onChange={(e) => {
              if (!e.target.value) return;
              setData({
                ...data,
                user_template:
                  data.user_template + "\n{{ facts." + e.target.value + " }}",
                required_labels: [
                  ...new Set([...data.required_labels, e.target.value]),
                ],
              });
            }}
          >
            <option value="">Choose an existing label</option>
            {latest(catalog.label).map((l) => (
              <option key={l.id} value={l.key}>
                {l.key} · v{l.version}
              </option>
            ))}
          </select>
        </label>
        <label>
          User prompt template
          <textarea
            aria-label="Prompt template"
            rows={8}
            value={data.user_template}
            onChange={(e) =>
              setData({ ...data, user_template: e.target.value })
            }
          />
        </label>
        <label>
          Required labels (comma separated)
          <input
            value={data.required_labels.join(",")}
            onChange={(e) =>
              setData({
                ...data,
                required_labels: e.target.value
                  .split(",")
                  .map((s) => s.trim())
                  .filter(Boolean),
              })
            }
          />
        </label>
        <label>
          Optional labels (comma separated)
          <input
            value={(data.optional_labels || []).join(",")}
            onChange={(e) =>
              setData({
                ...data,
                optional_labels: e.target.value
                  .split(",")
                  .map((s) => s.trim())
                  .filter(Boolean),
              })
            }
          />
        </label>
        <label>
          Model configuration reference
          <select value={data.model_configuration_ref || "environment/default"}>
            <option value="environment/default">
              Operator-managed provider / model
            </option>
          </select>
        </label>
        <label>
          Output JSON schema
          <textarea
            className="code"
            rows={8}
            value={outputSchema}
            onChange={(e) => setOutputSchema(e.target.value)}
          />
        </label>
        <div className="button-row">
          <button
            disabled={!admin}
            onClick={() =>
              onRun(async () => {
                const version =
                  Math.max(
                    ...catalog.prompt
                      .filter((p: RecordItem) => p.key === chosen.key)
                      .map((p: RecordItem) => p.version),
                  ) + 1;
                const p = await request("/prompts", "POST", {
                  key: chosen.key,
                  version,
                  data: { ...data, output_schema: JSON.parse(outputSchema) },
                });
                await refresh();
                setId(p.id);
                notify("Prompt saved as a new draft version");
              })
            }
          >
            Save new draft version
          </button>
          <button
            className="primary"
            disabled={!admin || chosen.status !== "draft"}
            onClick={() =>
              onRun(async () => {
                await request("/prompts/" + chosen.id, "PUT", {
                  key: chosen.key,
                  version: chosen.version,
                  data: { ...data, output_schema: JSON.parse(outputSchema) },
                });
                await request("/prompts/" + chosen.id + "/publish", "POST");
                await refresh();
                notify(
                  "Prompt version published; workflow references remain explicit",
                );
              })
            }
          >
            Publish saved prompt
          </button>
        </div>
      </section>
      <section className="panel">
        <h2>Readable preview and actual evidence</h2>
        <p>
          Previews resolve approved values from the selected report. Missing
          inputs and conflicts block rendering.
        </p>
        <button
          disabled={!report}
          onClick={() =>
            onRun(async () =>
              setPreview(
                await request("/prompts/" + chosen.id + "/preview", "POST", {
                  project_id: report.project_id,
                  report_id: report.report_id,
                  labels: data.required_labels,
                  resolution_policy: "approved_only",
                }),
              ),
            )
          }
        >
          Preview saved prompt with report facts
        </button>
        {preview && (
          <>
            <h3>Rendered prompt</h3>
            <pre>{preview.rendered}</pre>
            <h3>Evidence references</h3>
            <pre>{pretty(preview.evidence)}</pre>
          </>
        )}
      </section>
    </div>
  );
}
function Schedules({ catalog, report, onRun, refresh, admin }: any) {
  const [workflow, setWorkflow] = useState("");
  const [binding, setBinding] = useState("");
  const [cron, setCron] = useState("0 8 * * *");
  const [zone, setZone] = useState("UTC");
  const [overlap, setOverlap] = useState("SKIP");
  const [doc, setDoc] = useState("");
  return (
    <div className="split">
      <section className="panel">
        <h2>Pinned Temporal schedules</h2>
        <p>Changing a button binding does not repoint existing schedules.</p>
        <SelectRecords
          label="Published workflow version"
          value={workflow}
          set={setWorkflow}
          records={
            catalog.workflow?.filter(
              (w: RecordItem) => w.status === "published",
            ) || []
          }
        />
        <SelectRecords
          label="Pinned binding revision"
          value={binding}
          set={setBinding}
          records={
            catalog.binding?.filter(
              (b: RecordItem) => b.data.workflow_id === workflow,
            ) || []
          }
        />
        <label>
          Cron expression
          <input value={cron} onChange={(e) => setCron(e.target.value)} />
        </label>
        <label>
          IANA timezone
          <input value={zone} onChange={(e) => setZone(e.target.value)} />
        </label>
        <label>
          Overlap policy
          <select value={overlap} onChange={(e) => setOverlap(e.target.value)}>
            {["SKIP", "BUFFER_ONE", "CANCEL_OTHER"].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <SelectRecords
          label="Explicit source (if required)"
          value={doc}
          set={setDoc}
          records={catalog.document || []}
        />
        <button
          disabled={!admin || !workflow || !report}
          onClick={() =>
            onRun(async () => {
              await request("/schedules", "POST", {
                workflow_id: workflow,
                binding_id: binding || null,
                project_id: report.project_id,
                report_id: report.report_id,
                cron,
                timezone: zone,
                inputs: doc ? { document_id: doc } : {},
                overlap_policy: overlap,
                enabled: true,
              });
              await refresh();
            })
          }
        >
          Create pinned schedule
        </button>
      </section>
      <section className="panel">
        {catalog.schedule?.map((s: RecordItem) => (
          <div key={s.id} className="proposal">
            <h3>
              {s.data.cron} · {s.data.timezone}
            </h3>
            <span className={"badge " + s.status}>{s.status}</span>
            <p>Workflow {s.data.workflow_id}</p>
            <p>
              {s.data.sync_error ||
                (s.data.applied
                  ? "Temporal acknowledged"
                  : "Pending synchronization")}
            </p>
            <div className="button-row">
              {["pause", "resume"].map((op) => (
                <button
                  key={op}
                  disabled={!admin}
                  onClick={() =>
                    onRun(async () => {
                      await request("/schedules/" + s.id + "/" + op, "POST");
                      await refresh();
                    })
                  }
                >
                  {op}
                </button>
              ))}
              <button
                disabled={!admin}
                onClick={() =>
                  onRun(async () => {
                    await request("/schedules/" + s.id, "DELETE");
                    await refresh();
                  })
                }
              >
                Delete
              </button>
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
