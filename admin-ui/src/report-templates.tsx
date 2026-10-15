import { useState, useEffect, useRef, type CSSProperties } from "react";
import {
  request,
  artifact,
  pretty,
  type Catalog,
  type RecordItem,
} from "./api";
import { CountsTable } from "./evidence";
import "./report-templates.css";
const sections = [
  "Templates",
  "Template Designer",
  "Section & Heading Manager",
  "Styles & Branding",
  "Form Fields",
  "Workflow Output Mappings",
  "Template Preview",
  "Template Versions",
  "Professional Report",
];
export function resolvedStyles(rows: any[]): Record<string, any> {
  const done: Record<string, any> = {};
  const base = {
    font_family: "Arial",
    font_size_pt: 11,
    font_weight: "normal",
    font_color: "#1F2937",
    alignment: "left",
    space_before_pt: 0,
    space_after_pt: 6,
    line_spacing: 1.15,
    indent_pt: 0,
  };
  const resolve = (id: string, seen: string[] = []): any => {
    if (seen.includes(id)) return base;
    const row = rows.find((x) => x.style_id === id);
    if (!row) return base;
    return (
      done[id] ||
      (done[id] = {
        ...(row.based_on ? resolve(row.based_on, [...seen, id]) : base),
        ...Object.fromEntries(Object.entries(row).filter(([, v]) => v != null)),
      })
    );
  };
  rows.forEach((r) => resolve(r.style_id));
  return done;
}
export function orderedSections(rows: any[]): any[] {
  const result: any[] = [],
    seen = new Set();
  const visit = (parent: string | null) => {
    for (const row of rows) {
      if ((row.parent_id || null) === parent && !seen.has(row.section_id)) {
        seen.add(row.section_id);
        result.push(row);
        visit(row.section_id);
      }
    }
  };
  visit(null);
  return result;
}
export function sectionNumbers(rows: any[]): Record<string, string> {
  const result: Record<string, string> = {},
    counts: Record<string, number> = {};
  const resolve = (row: any, trail: string[] = []): string => {
    if (row.section_id in result) return result[row.section_id];
    if (trail.includes(row.section_id)) return "?";
    if ((row.numbering || "manual") !== "automatic")
      return (result[row.section_id] =
        row.numbering === "none" ? "" : row.display_number || "");
    const parent = rows.find((x) => x.section_id === row.parent_id);
    const prefix = parent ? resolve(parent, [...trail, row.section_id]) : "";
    const key = row.parent_id || "";
    counts[key] = (counts[key] || 0) + 1;
    return (result[row.section_id] =
      (prefix ? prefix + "." : "") + counts[key]);
  };
  rows.forEach((row) => resolve(row));
  return result;
}
const css = (s: any): CSSProperties => ({
  fontFamily: s.font_family,
  fontSize: s.font_size_pt + "pt",
  fontWeight: s.font_weight,
  color: s.font_color,
  textAlign: s.alignment,
  marginTop: s.space_before_pt + "pt",
  marginBottom: s.space_after_pt + "pt",
  lineHeight: s.line_spacing,
  marginLeft: s.indent_pt + "pt",
});
function Input({
  label,
  value,
  onChange,
  type = "text",
  disabled = false,
}: any) {
  return (
    <label>
      {label}
      <input
        aria-label={label}
        type={type}
        value={value ?? ""}
        disabled={disabled}
        onChange={(e) =>
          onChange(type === "number" ? Number(e.target.value) : e.target.value)
        }
      />
    </label>
  );
}
function Select({ label, value, onChange, options, disabled = false }: any) {
  return (
    <label>
      {label}
      <select
        aria-label={label}
        value={value || ""}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((x: any) => (
          <option
            key={typeof x === "string" ? x : x.value}
            value={typeof x === "string" ? x : x.value}
          >
            {typeof x === "string" ? x : x.label}
          </option>
        ))}
      </select>
    </label>
  );
}
function Check({ label, value, onChange, disabled = false }: any) {
  return (
    <label className="rt-check">
      <input
        type="checkbox"
        checked={!!value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      {label}
    </label>
  );
}
function Value({ value, type }: { value: any; type: string }) {
  if (value == null) return <em>Awaiting accepted content</em>;
  if (type === "table")
    return value.rows?.[0]?.counts ? (
      <CountsTable value={value} />
    ) : (
      <table>
        <thead>
          <tr>
            {value.columns.map((c: string) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {value.rows.map((r: any, i: number) => (
            <tr key={i}>
              {value.columns.map((c: string, j: number) => (
                <td key={c}>
                  {String((Array.isArray(r) ? r[j] : r[c]) ?? "Unknown")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    );
  if (type === "rich_text")
    return (
      <>
        {value.map((x: any, i: number) => (
          <p key={i}>{x.text}</p>
        ))}
      </>
    );
  return (
    <span className="rt-text">
      {typeof value === "object" ? pretty(value) : String(value)}
    </span>
  );
}
export function ValueEditor({ value, type, onChange }: any) {
  if (type === "table" && value?.rows?.[0]?.counts)
    return (
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Database</th>
              {value.columns.map((c: string) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {value.rows.map((r: any, i: number) => (
              <tr key={i}>
                <td>{r.database}</td>
                {value.columns.map((c: string) => (
                  <td key={c}>
                    <input
                      aria-label={`${r.database} ${c}`}
                      type="number"
                      min="0"
                      value={r.counts[c] ?? ""}
                      placeholder="Unknown"
                      onChange={(e) => {
                        const next = structuredClone(value);
                        next.rows[i].counts[c] =
                          e.target.value === "" ? null : Number(e.target.value);
                        onChange(next);
                      }}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  if (type === "boolean")
    return <Check label="Value" value={value} onChange={onChange} />;
  if (type === "rich_text")
    return (
      <textarea
        aria-label="Rich text paragraphs"
        rows={6}
        value={(value || []).map((p: any) => p.text).join("\n\n")}
        onChange={(e) =>
          onChange(e.target.value.split(/\n\n/).map((text) => ({ text })))
        }
      />
    );
  if (["object", "collection", "image", "table"].includes(type))
    return (
      <textarea
        aria-label="Structured value"
        rows={7}
        defaultValue={pretty(value)}
        onBlur={(e) => {
          try {
            onChange(JSON.parse(e.target.value));
          } catch {}
        }}
      />
    );
  return (
    <textarea
      aria-label="Content value"
      rows={5}
      value={value ?? ""}
      onChange={(e) =>
        onChange(type === "number" ? Number(e.target.value) : e.target.value)
      }
    />
  );
}
export function ReportTemplates({
  admin,
  catalog,
  report,
  refresh,
  notify,
}: {
  admin: boolean;
  catalog: Catalog;
  report?: RecordItem;
  refresh: () => Promise<any>;
  notify: (s: string) => void;
}) {
  const [starterScope, setStarterScope] = useState("organization");
  const [tab, setTab] = useState(
    admin
      ? sessionStorage.getItem("report-template-tab") || "Templates"
      : "Professional Report",
  );
  const [items, setItems] = useState<RecordItem[]>([]);
  const [id, setId] = useState(
    sessionStorage.getItem("report-template-id") || "",
  );
  const [t, setT] = useState<any>(null);
  const [record, setRecord] = useState<RecordItem>();
  const [sectionId, setSectionId] = useState("");
  const [elementId, setElementId] = useState("");
  const [stylesId, setStyleId] = useState("body");
  const [assets, setAssets] = useState<RecordItem[]>([]);
  const [components, setComponents] = useState<RecordItem[]>([]);
  const [assignments, setAssignments] = useState<RecordItem[]>([]);
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState("");
  const [actual, setActual] = useState("");
  const [activeJob, setActiveJob] = useState("");
  const [key, setKey] = useState("custom-template");
  const editable = admin && record?.status === "draft";
  const sec =
    t?.sections.find((s: any) => s.section_id === sectionId) || t?.sections[0];
  const element = sec?.elements.find((e: any) => e.element_id === elementId);
  const style =
    t?.styles.find((s: any) => s.style_id === stylesId) || t?.styles[0];
  const resolved = t ? resolvedStyles(t.styles) : {};
  const ordered = t ? orderedSections(t.sections) : [];
  const numbers = t ? sectionNumbers(ordered) : {};
  const sectionEnabled = (s: any): boolean =>
    s.enabled &&
    (s.parent_id
      ? sectionEnabled(
          t.sections.find((x: any) => x.section_id === s.parent_id) || {
            enabled: false,
          },
        )
      : true);
  async function load() {
    const [a, b, c, d] = await Promise.all([
      request("/report-templates"),
      request("/report-brand-assets"),
      request("/report-components"),
      request("/report-template-assignments"),
    ]);
    setItems(a);
    setAssets(b);
    setComponents(c);
    setAssignments(d);
  }
  const task = async (fn: () => Promise<any>) => {
    notify("");
    setFailure("");
    setBusy(true);
    try {
      return await fn();
    } catch (e: any) {
      setFailure(e.message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    load().catch((e) => setFailure(e.message));
  }, []);
  useEffect(() => {
    if (!id) return;
    sessionStorage.setItem("report-template-id", id);
    request("/report-templates/" + id)
      .then((r) => {
        setRecord(r);
        const data = structuredClone(r.data);
        [
          "creator",
          "draft_revision",
          "updated_by",
          "published_by",
          "published_at",
          "archived",
        ].forEach((k) => delete data[k]);
        setT(data);
        setKey(r.key);
        setSectionId(data.sections[0].section_id);
        setElementId("");
      })
      .catch((e) => setFailure(e.message));
  }, [id]);
  useEffect(() => {
    if (!activeJob) return;
    let stopped = false;
    const timer = setInterval(async () => {
      try {
        const e = await request("/executions/" + activeJob);
        if (["completed", "failed", "cancelled"].includes(e.status)) {
          clearInterval(timer);
          if (!stopped) {
            setActiveJob("");
            if (e.status === "completed") {
              const xs = await request(
                "/reports/" + report!.report_id + "/exports",
              );
              const x = xs.find((x: any) => x.data.execution_id === activeJob);
              if (x)
                setActual(await artifact("/report-exports/" + x.id + "/pdf"));
              notify("Actual DOCX/PDF rendering completed");
            } else
              setFailure(
                e.data.last_error || e.data.error || "Rendering failed",
              );
          }
        }
      } catch (e: any) {
        if (!stopped) setFailure(e.message);
      }
    }, 1000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [activeJob]);
  useEffect(
    () => () => {
      if (actual) URL.revokeObjectURL(actual);
    },
    [actual],
  );
  const patch = (change: any) => setT({ ...t, ...change });
  const patchSection = (change: any) =>
    patch({
      sections: t.sections.map((s: any) =>
        s.section_id === sec.section_id ? { ...s, ...change } : s,
      ),
    });
  const patchElement = (change: any) =>
    patchSection({
      elements: sec.elements.map((e: any) =>
        e.element_id === element.element_id ? { ...e, ...change } : e,
      ),
    });
  const patchStyle = (change: any) =>
    patch({
      styles: t.styles.map((s: any) =>
        s.style_id === style.style_id ? { ...s, ...change } : s,
      ),
    });
  const save = async () => {
    const r = await request("/report-templates/" + id, "PUT", {
      key,
      expected_revision: record!.data.draft_revision,
      data: t,
    });
    setRecord(r);
    await load();
    notify("Template draft saved");
    return r;
  };
  const newElement = (kind: string) => {
    const next = {
      element_id: "block_" + crypto.randomUUID().slice(0, 8),
      kind,
      text: kind === "text" ? "New paragraph" : "",
      style_id: "body",
      heading_level: 2,
      ...(kind === "slot"
        ? {
            slot_id: t.slots.find((x: any) => x.section_id === sec.section_id)
              ?.slot_id,
          }
        : {}),
      ...(kind === "component" ? { component_id: components[0]?.id } : {}),
    };
    patchSection({ elements: [...sec.elements, next] });
    setElementId(next.element_id);
  };
  const render = async (preview: boolean) => {
    if (!report)
      throw Error(
        "Create/select a test report in Professional Workbench first",
      );
    const e = preview
      ? await request(
          "/report-templates/" +
            id +
            "/preview?report_id=" +
            encodeURIComponent(report.report_id),
          "POST",
          { expected_revision: report.data.revision, preview: true },
        )
      : await request(
          "/reports/" + report.report_id + "/render",
          "POST",
          { expected_revision: report.data.revision, preview: false },
          { "Idempotency-Key": crypto.randomUUID() },
        );
    setActiveJob(e.id);
    notify("Real Temporal rendering queued; waiting for server status");
  };
  return (
    <div className="rt-module">
      <div className="rt-tabs">
        {sections
          .filter((x) => admin || x === "Professional Report")
          .map((x) => (
            <button
              className={tab === x ? "selected" : ""}
              key={x}
              onClick={() => setTab(x)}
            >
              {x}
            </button>
          ))}
      </div>
      {failure && (
        <div role="alert" className="notice error">
          {failure}
        </div>
      )}
      {tab === "Templates" || tab === "Template Versions" ? (
        <section className="panel">
          <div className="panel-head">
            <h2>Versioned report templates</h2>
            <Select
              label="New template scope"
              value={starterScope}
              options={["organization", "global"]}
              onChange={setStarterScope}
            />
            <button
              disabled={busy}
              onClick={() =>
                task(async () => {
                  const r = await request(
                    "/report-template-starter?configuration_scope=" +
                      starterScope,
                    "POST",
                  );
                  await load();
                  setId(r.id);
                  setTab("Template Designer");
                })
              }
            >
              Create Section 6.1 sample template
            </button>
          </div>
          <p>
            Publishing and activating an assignment are separate. Existing
            reports retain their pinned version.
          </p>
          <div className="rt-list">
            {items.map((r) => (
              <article key={r.id}>
                <h3>{r.data.name}</h3>
                <span className="badge">
                  v{r.version} · {r.status}
                </span>
                <p>
                  {r.organization_id} · {r.key}
                </p>
                <button
                  onClick={() => {
                    setId(r.id);
                    setTab("Template Designer");
                  }}
                >
                  Open template
                </button>
                <button
                  onClick={() =>
                    task(async () => {
                      const next = prompt(
                        "New key (leave unchanged to create next version)",
                        r.key,
                      );
                      if (!next) return;
                      const x = await request(
                        "/report-templates/" + r.id + "/duplicate",
                        "POST",
                        { key: next },
                      );
                      await load();
                      setId(x.id);
                      setTab("Template Designer");
                    })
                  }
                >
                  Duplicate to draft
                </button>
                {r.status === "published" && (
                  <>
                    <button
                      onClick={() =>
                        task(async () => {
                          const a = assignments.find(
                            (a) =>
                              a.key === r.data.report_type &&
                              a.organization_id === r.organization_id,
                          );
                          await request(
                            "/report-template-assignments",
                            "POST",
                            {
                              template_id: r.id,
                              expected_revision: a?.data.revision || 0,
                              global_default:
                                r.organization_id === "__global__",
                            },
                          );
                          await load();
                          notify(
                            "Template assignment activated; existing reports unchanged",
                          );
                        })
                      }
                    >
                      Activate assignment
                    </button>
                    <button
                      disabled={!report}
                      onClick={() =>
                        task(async () => {
                          await request(
                            "/reports/" + report!.report_id + "/template",
                            "POST",
                            {
                              template_id: r.id,
                              expected_revision: report!.data.revision,
                              reason:
                                "Explicit template assignment from designer",
                            },
                          );
                          await refresh();
                          notify("Test report pinned to template version");
                        })
                      }
                    >
                      Pin to selected report
                    </button>
                  </>
                )}
              </article>
            ))}
          </div>
        </section>
      ) : tab === "Workflow Output Mappings" ? (
        <OutputMapping
          catalog={catalog}
          templates={items}
          report={report}
          task={task}
          notify={notify}
          refresh={refresh}
        />
      ) : tab === "Professional Report" ? (
        <ProfessionalReport
          report={report}
          task={task}
          notify={notify}
          refresh={refresh}
        />
      ) : !t ? (
        <div className="empty">Create or open a template first.</div>
      ) : (
        <>
          <div className="panel">
            <Input
              label="Template display name"
              value={t.name}
              disabled={!editable}
              onChange={(v: string) => patch({ name: v })}
            />
            <Input
              label="Report type key"
              value={t.report_type}
              disabled={!editable}
              onChange={(v: string) => patch({ report_type: v })}
            />
            <Input
              label="Template description"
              value={t.description}
              disabled={!editable}
              onChange={(v: string) => patch({ description: v })}
            />
          </div>
          <div className="panel rt-toolbar">
            <Select
              label="Template version"
              value={id}
              onChange={setId}
              options={items.map((x) => ({
                value: x.id,
                label: x.data.name + " · v" + x.version + " · " + x.status,
              }))}
            />
            <span className="badge">
              {record?.status} · revision {record?.data.draft_revision}
            </span>
            <button disabled={!editable || busy} onClick={() => task(save)}>
              Save template draft
            </button>
            <button
              disabled={!editable || busy}
              onClick={() =>
                task(async () => {
                  await save();
                  await request(
                    "/report-templates/" + id + "/validate",
                    "POST",
                  );
                  notify("Template configuration valid");
                })
              }
            >
              Validate template
            </button>
            <button
              disabled={!editable || busy}
              onClick={() =>
                task(async () => {
                  await save();
                  const r = await request(
                    "/report-templates/" + id + "/publish",
                    "POST",
                  );
                  setRecord(r);
                  await load();
                  notify(
                    "Immutable template version published; assignment unchanged",
                  );
                })
              }
            >
              Publish template version
            </button>
          </div>
          {tab === "Styles & Branding" ? (
            <div className="rt-columns">
              <section className="panel">
                <h2>Reusable styles</h2>
                <Select
                  label="Style"
                  value={style?.style_id}
                  onChange={setStyleId}
                  options={t.styles.map((s: any) => s.style_id)}
                />
                <StyleEditor
                  style={style}
                  disabled={!editable}
                  onChange={patchStyle}
                  styles={t.styles}
                />
                <button
                  disabled={!editable}
                  onClick={() => {
                    const k = prompt("Stable style ID");
                    if (k)
                      patch({
                        styles: [
                          ...t.styles,
                          { style_id: k, based_on: "body" },
                        ],
                      });
                  }}
                >
                  Add reusable style
                </button>
              </section>
              <section className="panel">
                <h2>Organization branding & page</h2>
                {[
                  "display_name",
                  "header",
                  "footer",
                  "confidentiality",
                  "brand_color",
                ].map((k) => (
                  <Input
                    key={k}
                    label={k.replaceAll("_", " ")}
                    value={t.branding[k]}
                    disabled={!editable}
                    type={k === "brand_color" ? "color" : "text"}
                    onChange={(v: any) =>
                      patch({ branding: { ...t.branding, [k]: v } })
                    }
                  />
                ))}
                <Select
                  label="Default font"
                  value={t.branding.default_font || "Arial"}
                  options={["Arial", "Times New Roman", "Courier New"]}
                  disabled={!editable}
                  onChange={(v: string) =>
                    patch({
                      branding: { ...t.branding, default_font: v },
                      styles: t.styles.map((s: any) =>
                        s.style_id === "body" ? { ...s, font_family: v } : s,
                      ),
                    })
                  }
                />
                <Check
                  label="Page numbering"
                  value={t.branding.page_numbers}
                  disabled={!editable}
                  onChange={(v: boolean) =>
                    patch({ branding: { ...t.branding, page_numbers: v } })
                  }
                />
                {["primary_logo_id", "secondary_logo_id"].map((k) => (
                  <Select
                    key={k}
                    label={k.replaceAll("_", " ")}
                    value={t.branding[k]}
                    disabled={!editable}
                    options={[
                      { value: "", label: "No logo" },
                      ...assets.map((a) => ({
                        value: a.id,
                        label: a.data.filename,
                      })),
                    ]}
                    onChange={(v: string) =>
                      patch({ branding: { ...t.branding, [k]: v || null } })
                    }
                  />
                ))}
                <label>
                  Upload logo (PNG/JPEG only)
                  <input
                    type="file"
                    accept="image/png,image/jpeg"
                    disabled={!editable}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f)
                        task(async () => {
                          const fd = new FormData();
                          fd.append("file", f);
                          const a = await request(
                            "/report-brand-assets",
                            "POST",
                            fd,
                          );
                          await load();
                          patch({
                            branding: { ...t.branding, primary_logo_id: a.id },
                          });
                          notify("Validated logo saved");
                        });
                    }}
                  />
                </label>
                <Select
                  label="Paper size"
                  value={t.page.size}
                  disabled={!editable}
                  options={["Letter", "A4"]}
                  onChange={(v: string) =>
                    patch({ page: { ...t.page, size: v } })
                  }
                />
                {["top", "bottom", "left", "right"].map((k) => (
                  <Input
                    key={k}
                    label={"Margin " + k + " (mm)"}
                    type="number"
                    value={t.page["margin_" + k + "_mm"]}
                    disabled={!editable}
                    onChange={(v: number) =>
                      patch({ page: { ...t.page, ["margin_" + k + "_mm"]: v } })
                    }
                  />
                ))}
              </section>
            </div>
          ) : tab === "Form Fields" ? (
            <FieldRegistry t={t} patch={patch} editable={editable} />
          ) : tab === "Template Preview" ? (
            <section className="panel">
              <h2>Template preview</h2>
              <p>
                The designer is approximate. This preview runs the actual server
                renderers against the selected report, with explicit
                missing-content markers.
              </p>
              <button
                disabled={!report || !!activeJob}
                onClick={() => task(() => render(true))}
              >
                {activeJob
                  ? "Rendering in Temporal…"
                  : "Render actual export preview"}
              </button>
              {actual && (
                <iframe
                  title="Actual PDF preview"
                  src={actual}
                  className="rt-pdf"
                />
              )}
            </section>
          ) : (
            <div className="rt-designer">
              <aside className="panel rt-tree">
                <h3>Report structure</h3>
                <p>
                  Drag to reorder. Stable IDs do not change when numbering
                  changes.
                </p>
                {t.sections.map((s: any) => (
                  <button
                    key={s.section_id}
                    draggable={editable}
                    onDragStart={() => setDrag(s.section_id)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      if (!editable || drag === s.section_id) return;
                      const xs = [...t.sections];
                      const from = xs.findIndex((x) => x.section_id === drag);
                      const [row] = xs.splice(from, 1);
                      xs.splice(
                        xs.findIndex((x) => x.section_id === s.section_id),
                        0,
                        row,
                      );
                      patch({ sections: xs });
                    }}
                    className={
                      sec?.section_id === s.section_id ? "selected" : ""
                    }
                    style={{ marginLeft: s.parent_id ? 14 : 0 }}
                    onClick={() => {
                      setSectionId(s.section_id);
                      setElementId("");
                    }}
                  >
                    {numbers[s.section_id]} {s.heading}
                    {!s.enabled ? " (disabled)" : ""}
                  </button>
                ))}
                <button
                  disabled={!editable}
                  onClick={() => {
                    const k = prompt("Stable section ID");
                    if (k) {
                      patch({
                        sections: [
                          ...t.sections,
                          {
                            section_id: k,
                            heading: "New section",
                            display_number: "",
                            style_id: "heading_1",
                            elements: [],
                            enabled: true,
                            editable: true,
                            include_in_toc: true,
                            heading_level: 1,
                          },
                        ],
                      });
                      setSectionId(k);
                    }
                  }}
                >
                  Add section
                </button>
                <h3>Element library</h3>
                {[
                  "text",
                  "heading",
                  "slot",
                  "image",
                  "logo",
                  "page_break",
                  "toc",
                  "signature",
                  "appendix",
                  "component",
                ].map((k) => (
                  <button
                    key={k}
                    disabled={
                      !editable ||
                      (k === "slot" &&
                        !t.slots.some(
                          (x: any) => x.section_id === sec.section_id,
                        )) ||
                      (k === "component" && !components.length)
                    }
                    onClick={() => newElement(k)}
                  >
                    + {k.replaceAll("_", " ")}
                  </button>
                ))}
              </aside>
              <div className="rt-canvas">
                <div
                  className="rt-paper"
                  style={{
                    width: t.page.size === "A4" ? 650 : 668,
                    padding: `${t.page.margin_top_mm * 2}px ${t.page.margin_right_mm * 2}px ${t.page.margin_bottom_mm * 2}px ${t.page.margin_left_mm * 2}px`,
                  }}
                >
                  <small>{t.branding.header}</small>
                  {ordered
                    .filter((s: any) => sectionEnabled(s))
                    .map((s: any) => (
                      <section
                        key={s.section_id}
                        className={s.page_break_before ? "rt-pagebreak" : ""}
                      >
                        <h2
                          style={css(resolved[s.style_id])}
                          onClick={() => {
                            setSectionId(s.section_id);
                            setElementId("");
                          }}
                        >
                          {numbers[s.section_id]} {s.heading}
                        </h2>
                        {s.elements.map((e: any) => (
                          <div
                            key={e.element_id}
                            className={
                              "rt-block " +
                              (e.element_id === elementId ? "selected" : "")
                            }
                            onClick={() => {
                              setSectionId(s.section_id);
                              setElementId(e.element_id);
                            }}
                            style={css({
                              ...resolved[e.style_id],
                              ...Object.fromEntries(
                                Object.entries(e.overrides || {}).filter(
                                  ([, v]) => v != null,
                                ),
                              ),
                            })}
                          >
                            {e.kind === "slot" ? (
                              <div className="rt-slot">
                                {
                                  t.slots.find(
                                    (x: any) => x.slot_id === e.slot_id,
                                  )?.label
                                }{" "}
                                · dynamic accepted content
                              </div>
                            ) : e.kind === "logo" || e.kind === "image" ? (
                              <AssetPreview
                                id={e.asset_id || t.branding.primary_logo_id}
                                label={e.alt_text || "Organization logo"}
                                width={e.width_mm}
                              />
                            ) : e.kind === "page_break" ? (
                              <hr />
                            ) : e.kind === "toc" ? (
                              <div>
                                Table of contents
                                {t.sections
                                  .filter((x: any) => x.include_in_toc)
                                  .map((x: any) => (
                                    <p key={x.section_id}>
                                      {numbers[x.section_id]} {x.heading}
                                    </p>
                                  ))}
                              </div>
                            ) : e.kind === "component" ? (
                              <span>
                                Component ·{" "}
                                {
                                  components.find(
                                    (c) => c.id === e.component_id,
                                  )?.key
                                }
                              </span>
                            ) : (
                              <span className="rt-text">
                                {e.text || "[" + e.kind + "]"}
                              </span>
                            )}
                          </div>
                        ))}
                      </section>
                    ))}
                  <footer>
                    {t.branding.footer}{" "}
                    {t.branding.page_numbers ? " | Page 1" : ""}
                  </footer>
                </div>
                <small>
                  Approximate page-oriented preview · actual pagination is
                  server-rendered
                </small>
              </div>
              <aside className="panel rt-properties">
                <h3>{element ? "Element properties" : "Section properties"}</h3>
                {element ? (
                  <>
                    <code>{element.element_id}</code>
                    <Select
                      label="Element style"
                      value={element.style_id}
                      options={t.styles.map((s: any) => s.style_id)}
                      disabled={!editable}
                      onChange={(v: string) => patchElement({ style_id: v })}
                    />
                    {["text", "heading", "signature", "appendix"].includes(
                      element.kind,
                    ) && (
                      <label>
                        Text / restricted metadata placeholders
                        <textarea
                          rows={6}
                          value={element.text}
                          disabled={!editable}
                          onChange={(e) =>
                            patchElement({ text: e.target.value })
                          }
                        />
                        <small>
                          Supported: report_title, prepared_for, site_address,
                          project_number, report_date, client_name, prepared_by,
                          site_name
                        </small>
                      </label>
                    )}
                    {element.kind === "heading" && (
                      <Input
                        label="Heading level"
                        type="number"
                        value={element.heading_level}
                        disabled={!editable}
                        onChange={(v: number) =>
                          patchElement({ heading_level: v })
                        }
                      />
                    )}
                    {element.kind === "slot" && (
                      <Select
                        label="Content slot"
                        value={element.slot_id}
                        options={t.slots
                          .filter((x: any) => x.section_id === sec.section_id)
                          .map((x: any) => ({
                            value: x.slot_id,
                            label: x.label,
                          }))}
                        disabled={!editable}
                        onChange={(v: string) => patchElement({ slot_id: v })}
                      />
                    )}{" "}
                    {["image", "logo"].includes(element.kind) && (
                      <>
                        <Select
                          label="Image asset"
                          value={element.asset_id}
                          options={[
                            { value: "", label: "Organization primary logo" },
                            ...assets.map((a) => ({
                              value: a.id,
                              label: a.data.filename,
                            })),
                          ]}
                          disabled={!editable}
                          onChange={(v: string) =>
                            patchElement({ asset_id: v || null })
                          }
                        />
                        <Input
                          label="Width (mm)"
                          type="number"
                          value={element.width_mm || 45}
                          disabled={!editable}
                          onChange={(v: number) =>
                            patchElement({ width_mm: v })
                          }
                        />
                        <Input
                          label="Height bound (mm)"
                          type="number"
                          value={element.height_mm || 25}
                          disabled={!editable}
                          onChange={(v: number) =>
                            patchElement({ height_mm: v })
                          }
                        />
                        <Input
                          label="Alternative text"
                          value={element.alt_text}
                          disabled={!editable}
                          onChange={(v: string) =>
                            patchElement({ alt_text: v })
                          }
                        />
                        <small>
                          Document flow · proportions preserved within bounds
                        </small>
                      </>
                    )}
                    {element.kind === "component" && (
                      <Select
                        label="Published component version"
                        value={element.component_id}
                        options={components.map((c) => ({
                          value: c.id,
                          label: c.key + " · v" + c.version,
                        }))}
                        disabled={!editable}
                        onChange={(v: string) =>
                          patchElement({ component_id: v })
                        }
                      />
                    )}
                    <Check
                      label="Page break before block"
                      value={element.page_break_before}
                      disabled={!editable}
                      onChange={(v: boolean) =>
                        patchElement({ page_break_before: v })
                      }
                    />
                    <Select
                      label="Conditional inclusion"
                      value={element.condition?.slot_id || ""}
                      options={[
                        { value: "", label: "Always include" },
                        ...t.slots.map((s: any) => ({
                          value: s.slot_id,
                          label: "When " + s.label + " exists",
                        })),
                      ]}
                      disabled={!editable}
                      onChange={(v: string) =>
                        patchElement({
                          condition: v
                            ? { slot_id: v, operator: "exists" }
                            : null,
                        })
                      }
                    />
                    <details>
                      <summary>Explicit block style overrides</summary>
                      <StyleEditor
                        style={element.overrides || { style_id: "override" }}
                        styles={[]}
                        disabled={!editable}
                        onChange={(v: any) =>
                          patchElement({
                            overrides: {
                              style_id: "override",
                              ...element.overrides,
                              ...v,
                            },
                          })
                        }
                      />
                      <button
                        disabled={!editable}
                        onClick={() => patchElement({ overrides: null })}
                      >
                        Clear overrides
                      </button>
                    </details>
                    <button
                      disabled={!editable || element.kind === "component"}
                      onClick={() =>
                        task(async () => {
                          const key = prompt("Reusable component key");
                          if (!key) return;
                          await request("/report-components", "POST", {
                            key,
                            element,
                          });
                          await load();
                          notify("Immutable component version saved");
                        })
                      }
                    >
                      Save as reusable component
                    </button>
                    <button
                      disabled={!editable}
                      onClick={() =>
                        patchSection({
                          elements: sec.elements.filter(
                            (e: any) => e.element_id !== element.element_id,
                          ),
                        })
                      }
                    >
                      Delete block
                    </button>
                  </>
                ) : (
                  sec && (
                    <>
                      <code>Stable ID: {sec.section_id}</code>
                      <Input
                        label="Heading text"
                        value={sec.heading}
                        disabled={!editable}
                        onChange={(v: string) => patchSection({ heading: v })}
                      />
                      <Select
                        label="Section numbering"
                        value={sec.numbering || "manual"}
                        options={["manual", "automatic", "none"]}
                        disabled={!editable}
                        onChange={(v: string) => patchSection({ numbering: v })}
                      />
                      <Input
                        label="Displayed section number"
                        value={sec.display_number}
                        disabled={!editable}
                        onChange={(v: string) =>
                          patchSection({ display_number: v })
                        }
                      />
                      <Input
                        label="Heading level"
                        type="number"
                        value={sec.heading_level || 1}
                        disabled={!editable}
                        onChange={(v: number) =>
                          patchSection({ heading_level: v })
                        }
                      />
                      <Select
                        label="Heading style"
                        value={sec.style_id}
                        options={t.styles.map((s: any) => s.style_id)}
                        disabled={!editable}
                        onChange={(v: string) => patchSection({ style_id: v })}
                      />
                      <Select
                        label="Parent section"
                        value={sec.parent_id}
                        options={[
                          { value: "", label: "Root" },
                          ...t.sections
                            .filter((x: any) => x.section_id !== sec.section_id)
                            .map((x: any) => ({
                              value: x.section_id,
                              label: x.heading,
                            })),
                        ]}
                        disabled={!editable}
                        onChange={(v: string) =>
                          patchSection({ parent_id: v || null })
                        }
                      />
                      {[
                        ["enabled", "Section enabled"],
                        ["optional", "Optional section"],
                        ["editable", "Professional editable"],
                        ["include_in_toc", "Include in contents"],
                        ["page_break_before", "Start new page"],
                      ].map(([k, label]) => (
                        <Check
                          key={k}
                          label={label}
                          value={sec[k]}
                          disabled={!editable}
                          onChange={(v: boolean) => patchSection({ [k]: v })}
                        />
                      ))}
                    </>
                  )
                )}
              </aside>
            </div>
          )}
        </>
      )}
    </div>
  );
}
function StyleEditor({ style, styles, disabled, onChange }: any) {
  return (
    <>
      <Select
        label="Inherit from"
        value={style?.based_on}
        options={[
          { value: "", label: "Base defaults" },
          ...styles
            .filter((s: any) => s.style_id !== style.style_id)
            .map((s: any) => s.style_id),
        ]}
        disabled={disabled}
        onChange={(v: string) => onChange({ based_on: v || null })}
      />
      <Select
        label="Font family"
        value={style?.font_family}
        options={[
          { value: "", label: "Inherit" },
          "Arial",
          "Times New Roman",
          "Courier New",
        ]}
        disabled={disabled}
        onChange={(v: string) => onChange({ font_family: v || null })}
      />
      {[
        ["font_size_pt", "Font size (pt)"],
        ["space_before_pt", "Space before (pt)"],
        ["space_after_pt", "Space after (pt)"],
        ["line_spacing", "Line spacing"],
        ["indent_pt", "Indent (pt)"],
      ].map(([k, label]) => (
        <Input
          key={k}
          label={label}
          type="number"
          value={style?.[k]}
          disabled={disabled}
          onChange={(v: number) => onChange({ [k]: v })}
        />
      ))}
      <Select
        label="Font weight"
        value={style?.font_weight}
        options={[{ value: "", label: "Inherit" }, "normal", "bold"]}
        disabled={disabled}
        onChange={(v: string) => onChange({ font_weight: v || null })}
      />
      <Input
        label="Font color"
        type="color"
        value={style?.font_color || "#1F2937"}
        disabled={disabled}
        onChange={(v: string) => onChange({ font_color: v })}
      />
      <Select
        label="Alignment"
        value={style?.alignment}
        options={[
          { value: "", label: "Inherit" },
          "left",
          "center",
          "right",
          "justify",
        ]}
        disabled={disabled}
        onChange={(v: string) => onChange({ alignment: v || null })}
      />
      <Check
        label="Keep with next paragraph"
        value={style?.keep_with_next}
        disabled={disabled}
        onChange={(v: boolean) => onChange({ keep_with_next: v })}
      />
    </>
  );
}
function AssetPreview({ id, label, width }: any) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let live = true,
      u = "";
    if (id)
      artifact("/report-brand-assets/" + id + "/content").then((x) => {
        u = x;
        if (live) setUrl(x);
      });
    else setUrl("");
    return () => {
      live = false;
      if (u) URL.revokeObjectURL(u);
    };
  }, [id]);
  return url ? (
    <img
      alt={label}
      src={url}
      style={{ maxWidth: "100%", width: (width || 45) * 2, height: "auto" }}
    />
  ) : (
    <div className="rt-slot">{label} placeholder</div>
  );
}
function FieldRegistry({ t, patch, editable }: any) {
  const [selected, setSelected] = useState("");
  const slot = t.slots.find((x: any) => x.slot_id === selected) || t.slots[0];
  const update = (v: any) =>
    patch({
      slots: t.slots.map((s: any) =>
        s.slot_id === slot.slot_id ? { ...s, ...v } : s,
      ),
    });
  return (
    <div className="rt-columns">
      <section className="panel">
        <h2>Typed content slots</h2>
        <Select
          label="Slot"
          value={slot?.slot_id}
          options={t.slots.map((s: any) => ({
            value: s.slot_id,
            label: s.label,
          }))}
          onChange={setSelected}
        />
        {slot && (
          <>
            <code>{slot.slot_id}</code>
            <Input
              label="Slot label"
              value={slot.label}
              disabled={!editable}
              onChange={(v: string) => update({ label: v })}
            />
            <Select
              label="Slot section"
              value={slot.section_id}
              options={t.sections.map((s: any) => ({
                value: s.section_id,
                label: s.heading,
              }))}
              disabled={!editable}
              onChange={(v: string) => update({ section_id: v })}
            />
            <Check
              label="Required content"
              value={slot.required}
              disabled={!editable}
              onChange={(v: boolean) => update({ required: v })}
            />
            <Check
              label="Professional can edit"
              value={slot.editable}
              disabled={!editable}
              onChange={(v: boolean) => update({ editable: v })}
            />
            <p>Type: {slot.value_type} · review always required</p>
            <details>
              <summary>Advanced typed schema</summary>
              <textarea
                aria-label="Slot JSON schema"
                rows={12}
                defaultValue={pretty(slot.value_schema)}
                key={slot.slot_id}
                disabled={!editable}
                onBlur={(e) => {
                  try {
                    update({ value_schema: JSON.parse(e.target.value) });
                  } catch {}
                }}
              />
            </details>
            <button
              disabled={!editable}
              onClick={() => {
                const id = prompt("Stable field ID");
                if (id)
                  patch({
                    fields: [
                      ...t.fields,
                      {
                        field_id: id,
                        section_id: slot.section_id,
                        label: slot.label,
                        content_slot: slot.slot_id,
                        editable: true,
                        review_required: true,
                        display_order: t.fields.length,
                      },
                    ],
                  });
              }}
            >
              Create form-field view of this slot
            </button>
          </>
        )}
        <button
          disabled={!editable}
          onClick={() => {
            const id = prompt("Stable content slot ID");
            if (id)
              patch({
                slots: [
                  ...t.slots,
                  {
                    slot_id: id,
                    section_id: t.sections[0].section_id,
                    label: "New content",
                    value_type: "text",
                    value_schema: { type: "string" },
                    required: false,
                    editable: true,
                    review_required: true,
                  },
                ],
              });
          }}
        >
          Add text slot
        </button>
        <Select
          label="New slot type"
          value=""
          options={[
            { value: "", label: "Add another typed slot…" },
            "number",
            "date",
            "boolean",
            "rich_text",
            "object",
            "collection",
            "image",
            "table",
          ]}
          disabled={!editable}
          onChange={(type: string) => {
            if (!type) return;
            const id = prompt("Stable slot ID");
            if (!id) return;
            const schema =
              type === "rich_text"
                ? {
                    type: "array",
                    items: {
                      type: "object",
                      properties: { text: { type: "string" } },
                      required: ["text"],
                      additionalProperties: false,
                    },
                  }
                : type === "image"
                  ? {
                      type: "object",
                      properties: { asset_id: { type: "string" } },
                      required: ["asset_id"],
                      additionalProperties: false,
                    }
                  : type === "table"
                    ? {
                        type: "object",
                        properties: {
                          columns: { type: "array", items: { type: "string" } },
                          rows: { type: "array", items: { type: "object" } },
                        },
                        required: ["columns", "rows"],
                      }
                    : {
                        type:
                          ({ date: "string", collection: "array" } as any)[
                            type
                          ] || type,
                        ...(type === "collection"
                          ? { items: { type: "string" } }
                          : {}),
                      };
            patch({
              slots: [
                ...t.slots,
                {
                  slot_id: id,
                  section_id: t.sections[0].section_id,
                  label: "New " + type,
                  value_type: type,
                  value_schema: schema,
                  required: false,
                  editable: true,
                  review_required: true,
                },
              ],
            });
          }}
        />
      </section>
      <section className="panel">
        <h2>Form field registry</h2>
        <p>
          Each form field is a view of its canonical content slot. Values are
          not copied into a second form store.
        </p>
        {t.fields.map((f: any) => (
          <article className="rt-field" key={f.field_id}>
            <code>{f.field_id}</code>
            <Input
              label={"Field label " + f.field_id}
              value={f.label}
              disabled={!editable}
              onChange={(v: string) =>
                patch({
                  fields: t.fields.map((x: any) =>
                    x.field_id === f.field_id ? { ...x, label: v } : x,
                  ),
                })
              }
            />
            <Input
              label={"Field description " + f.field_id}
              value={f.description || ""}
              disabled={!editable}
              onChange={(v: string) =>
                patch({
                  fields: t.fields.map((x: any) =>
                    x.field_id === f.field_id ? { ...x, description: v } : x,
                  ),
                })
              }
            />
            <Input
              label={"Display order " + f.field_id}
              type="number"
              value={f.display_order || 0}
              disabled={!editable}
              onChange={(v: number) =>
                patch({
                  fields: t.fields.map((x: any) =>
                    x.field_id === f.field_id ? { ...x, display_order: v } : x,
                  ),
                })
              }
            />
            <Select
              label={"Field content slot " + f.field_id}
              value={f.content_slot}
              options={t.slots.map((s: any) => ({
                value: s.slot_id,
                label: s.label,
              }))}
              disabled={!editable}
              onChange={(v: string) =>
                patch({
                  fields: t.fields.map((x: any) =>
                    x.field_id === f.field_id
                      ? {
                          ...x,
                          content_slot: v,
                          section_id: t.slots.find((s: any) => s.slot_id === v)
                            .section_id,
                        }
                      : x,
                  ),
                })
              }
            />
            <Check
              label={"Form field editable " + f.field_id}
              value={f.editable}
              disabled={!editable}
              onChange={(v: boolean) =>
                patch({
                  fields: t.fields.map((x: any) =>
                    x.field_id === f.field_id ? { ...x, editable: v } : x,
                  ),
                })
              }
            />
            <p>{f.content_slot} · mandatory review</p>
          </article>
        ))}
      </section>
    </div>
  );
}
function OutputMapping({
  catalog,
  templates,
  report,
  task,
  notify,
  refresh,
}: any) {
  const [saved, setSaved] = useState<any[]>([]),
    [contracts, setContracts] = useState<any[]>([]),
    [tid, setTid] = useState(""),
    [aid, setAid] = useState("radius.extract_counts"),
    [wid, setWid] = useState(""),
    [rules, setRules] = useState<any[]>([]),
    [source, setSource] = useState("/counts"),
    [kind, setKind] = useState("form_field"),
    [dest, setDest] = useState(""),
    [mode, setMode] = useState("identity"),
    [options, setOptions] = useState("{}");
  const load = async () => {
    setSaved(await request("/workflow-output-mappings"));
    setContracts(await request("/report-mapping-contracts"));
  };
  useEffect(() => {
    load();
  }, []);
  const template =
    templates.find((x: any) => x.id === tid) ||
    templates.find((x: any) => x.status === "published");
  const contract = contracts.find((x) => x.action_id === aid);
  const workflows = (catalog.workflow || []).filter(
    (x: any) =>
      x.status === "published" &&
      x.data.output_contract === contract?.output_contract,
  );
  const workflow = workflows.find((x: any) => x.id === wid) || workflows[0];
  const targets =
    template?.data[kind === "form_field" ? "fields" : "slots"] || [];
  return (
    <section className="panel">
      <h2>Workflow output mapping</h2>
      <p>
        Connect typed canonical workflow results to registered destinations.
        Professional review is mandatory; activation creates a new binding
        revision.
      </p>
      <div className="rt-columns">
        <div>
          <Select
            label="Mapping template version"
            value={template?.id}
            options={templates
              .filter((x: any) => x.status === "published")
              .map((x: any) => ({
                value: x.id,
                label: x.data.name + " v" + x.version,
              }))}
            onChange={(v: string) => {
              setTid(v);
              setRules([]);
            }}
          />
          <Select
            label="Mapping action"
            value={aid}
            options={contracts.map((x) => x.action_id)}
            onChange={(v: string) => {
              setAid(v);
              setSource(
                v === "radius.extract_counts" ? "/counts" : "/narrative",
              );
              setDest("");
              setRules([]);
            }}
          />
          <Select
            label="Mapping workflow version"
            value={workflow?.id}
            options={workflows.map((x: any) => ({
              value: x.id,
              label: x.data.name + " v" + x.version,
            }))}
            onChange={setWid}
          />
          <h3>Declared outputs</h3>
          {Object.entries(contract?.schema.properties || {}).map(
            ([k, v]: any) => (
              <button key={k} onClick={() => setSource("/" + k)}>
                /{k} [{v.type || "constant"}]
              </button>
            ),
          )}
          <Input
            label="Source JSON Pointer"
            value={source}
            onChange={setSource}
          />
        </div>
        <div>
          <h3>Destination targets</h3>
          <Select
            label="Destination type"
            value={kind}
            options={["form_field", "content_slot"]}
            onChange={(v: string) => {
              setKind(v);
              setDest("");
            }}
          />
          <Select
            label="Destination target"
            value={dest || targets[0]?.field_id || targets[0]?.slot_id}
            options={targets.map((x: any) => ({
              value: x.field_id || x.slot_id,
              label: x.label,
            }))}
            onChange={setDest}
          />
          <Select
            label="Safe transformation"
            value={mode}
            options={[
              "identity",
              "format_string",
              "format_date",
              "select_fields",
              "table_columns",
            ]}
            onChange={setMode}
          />
          {mode !== "identity" && (
            <label>
              Registered transformation options
              <textarea
                value={options}
                onChange={(e) => setOptions(e.target.value)}
              />
              <small>
                String: prefix/suffix. Date: format iso/long/short. Fields:
                fields list. Table: columns rename map.
              </small>
            </label>
          )}
          <p>
            Review required · missing output blocks · overwrite policy: propose
            revision
          </p>
          <button
            onClick={() =>
              task(async () =>
                setRules([
                  ...rules,
                  {
                    source_pointer: source,
                    destination_type: kind,
                    destination_id:
                      dest || targets[0]?.field_id || targets[0]?.slot_id,
                    transform: mode,
                    options: JSON.parse(mode === "identity" ? "{}" : options),
                    requires_review: true,
                    overwrite_policy: "propose_revision",
                    missing_behavior: "block",
                  },
                ]),
              )
            }
          >
            Connect output to destination
          </button>
        </div>
      </div>
      {rules.map((r, i) => (
        <div className="rt-field" key={i}>
          <code>{r.source_pointer}</code> → {r.destination_type}:{" "}
          {r.destination_id}
          <button onClick={() => setRules(rules.filter((_, n) => n !== i))}>
            Remove
          </button>
        </div>
      ))}
      <button
        disabled={!workflow || !template || !rules.length}
        onClick={() =>
          task(async () => {
            const kinds = new Set(rules.map((x) => x.destination_type));
            await request("/workflow-output-mappings", "POST", {
              key: aid.replaceAll(".", "-") + "-" + template.id.slice(0, 8),
              template_id: template.id,
              workflow_id: workflow.id,
              action_id: aid,
              mode:
                kinds.size === 2
                  ? "both"
                  : kinds.has("form_field")
                    ? "form"
                    : "report",
              rules,
            });
            await load();
            notify("Compatible output mapping published");
          })
        }
      >
        Validate & publish mapping version
      </button>
      <h3>Saved mappings</h3>
      {saved.map((m) => (
        <article className="rt-field" key={m.id}>
          <strong>
            {m.data.action_id} · v{m.version} · {m.data.mode}
          </strong>
          <p>
            Template {m.data.template_id} · {m.data.rules.length} targets
          </p>
          <button
            disabled={!report}
            onClick={() =>
              task(async () => {
                const b = (catalog.binding || [])
                  .filter(
                    (b: any) =>
                      b.data.action_id === m.data.action_id &&
                      b.organization_id !== "__global__",
                  )
                  .sort((a: any, b: any) => b.version - a.version)[0];
                if (!b)
                  throw Error(
                    "Activate the base button binding in Configure Button Workflow first",
                  );
                const data = {
                  ...b.data,
                  workflow_id: m.data.workflow_id,
                  output_mapping_id: m.id,
                  expected_revision: b.version,
                };
                [
                  "action_record_id",
                  "output_contract",
                  "result_handler_key",
                  "workflow_version",
                  "creator",
                  "activated_at",
                ].forEach((k) => delete data[k]);
                await request("/section-bindings", "POST", data);
                await refresh();
                notify("New binding revision activated with output mapping");
              })
            }
          >
            Activate mapping on button binding
          </button>
          <details>
            <summary>Mappings</summary>
            <pre>{pretty(m.data.rules)}</pre>
          </details>
        </article>
      ))}
    </section>
  );
}
export function ProfessionalReport({ report, task, notify, refresh }: any) {
  const [state, setState] = useState<any>(),
    [proposals, setProposals] = useState<any[]>([]),
    [exports, setExports] = useState<any[]>([]),
    [changes, setChanges] = useState<Record<string, any>>({}),
    [corrections, setCorrections] = useState<Record<string, any>>({}),
    [reason, setReason] = useState("Professional review and acceptance"),
    [job, setJob] = useState(""),
    [pdf, setPdf] = useState(""),
    [meta, setMeta] = useState<Record<string, string>>({});
  const loadSequence = useRef(0),
    metaRevision = useRef<number | null>(null),
    editRevision = useRef<number | null>(null);
  const load = async () => {
    if (!report) return;
    const sequence = ++loadSequence.current;
    const [s, p, x] = await Promise.all([
      request("/reports/" + report.report_id + "/content"),
      request("/reports/" + report.report_id + "/proposals"),
      request("/reports/" + report.report_id + "/exports"),
    ]);
    if (sequence !== loadSequence.current) return;
    setState(s);
    setProposals(p);
    setExports(x);
    if (metaRevision.current === null)
      setMeta(s.report.data.report_metadata || {});
  };
  useEffect(() => {
    load().catch(() => {});
  }, [report?.id, report?.data.revision]);
  useEffect(() => {
    if (!job) return;
    const timer = setInterval(async () => {
      try {
        const e = await request("/executions/" + job);
        if (["completed", "failed", "cancelled"].includes(e.status)) {
          clearInterval(timer);
          setJob("");
          await load();
          notify("Report rendering " + e.status);
        }
      } catch {}
    }, 1000);
    return () => clearInterval(timer);
  }, [job]);
  useEffect(
    () => () => {
      if (pdf) URL.revokeObjectURL(pdf);
    },
    [pdf],
  );
  if (!report)
    return (
      <div className="empty">
        Create/select a test report in Professional Workbench.
      </div>
    );
  if (!state?.template)
    return (
      <div className="panel">
        <h2>No pinned template</h2>A platform administrator must pin a published
        template to this report.
      </div>
    );
  const r = state.report,
    slots = state.template.data.slots;
  return (
    <div>
      <section className="panel">
        <h2>{r.data.title} · accepted report content</h2>
        <p>
          {state.template.data.name} v{state.template.version} · report revision{" "}
          {r.data.revision} · integration demonstration
        </p>
        <Input
          label="Review / edit explanation"
          value={reason}
          onChange={setReason}
        />
        <div className="rt-columns">
          {[
            "prepared_for",
            "site_address",
            "project_number",
            "report_date",
            "prepared_by",
          ].map((k) => (
            <Input
              key={k}
              label={k.replaceAll("_", " ")}
              value={meta[k] || ""}
              onChange={(v: string) => {
                if (metaRevision.current === null)
                  metaRevision.current = r.data.revision;
                setMeta({ ...meta, [k]: v });
              }}
            />
          ))}
        </div>
        <button
          onClick={() =>
            task(async () => {
              await request(
                "/reports/" + report.report_id + "/metadata",
                "PATCH",
                {
                  expected_revision: metaRevision.current ?? r.data.revision,
                  values: meta,
                },
              );
              metaRevision.current = null;
              await refresh();
              await load();
              notify("Report metadata saved");
            })
          }
        >
          Save report metadata
        </button>
        {slots.map((slot: any) => (
          <article className="rt-field" key={slot.slot_id}>
            <h3>{slot.label}</h3>
            <code>{slot.slot_id}</code>
            <small>
              {state.template.data.fields
                .filter((f: any) => f.content_slot === slot.slot_id)
                .map((f: any) => f.label)
                .join(", ")}{" "}
              · {state.content[slot.slot_id]?.origin || "Missing"}
            </small>
            {slot.editable && state.content[slot.slot_id] ? (
              <ValueEditor
                type={slot.value_type}
                value={
                  slot.slot_id in changes
                    ? changes[slot.slot_id]
                    : state.content[slot.slot_id].value
                }
                onChange={(v: any) => {
                  if (editRevision.current === null)
                    editRevision.current = r.data.revision;
                  setChanges({ ...changes, [slot.slot_id]: v });
                }}
              />
            ) : (
              <Value
                type={slot.value_type}
                value={state.content[slot.slot_id]?.value}
              />
            )}
          </article>
        ))}
        <button
          disabled={!Object.keys(changes).length}
          onClick={() =>
            task(async () => {
              await request(
                "/reports/" + report.report_id + "/content",
                "PATCH",
                {
                  expected_revision: editRevision.current ?? r.data.revision,
                  changes,
                  reason,
                },
              );
              setChanges({});
              editRevision.current = null;
              await refresh();
              await load();
              notify("Professional edits saved with original values preserved");
            })
          }
        >
          Save professional content edits
        </button>
      </section>
      <section className="panel">
        <h2>Proposed workflow changes</h2>
        <p>
          Existing accepted/manual values are preserved until explicit
          acceptance.
        </p>
        {proposals.map((p) => (
          <article className="rt-field" key={p.id}>
            <span className="badge">{p.status}</span>
            <p>
              Generated for revision {p.data.expected_revision} ·{" "}
              {p.data.execution_id}
            </p>
            {Object.entries(p.data.changes).map(([sid, value]) => {
              const slot = slots.find((s: any) => s.slot_id === sid);
              return (
                <div key={sid}>
                  <h3>{slot?.label || sid}</h3>
                  <div className="rt-columns">
                    <div>
                      <small>Current accepted value</small>
                      <Value
                        type={slot?.value_type}
                        value={state.content[sid]?.value}
                      />
                    </div>
                    <div>
                      <small>Proposed value</small>
                      {p.status === "proposed" ? (
                        <ValueEditor
                          type={slot?.value_type}
                          value={corrections[p.id]?.[sid] ?? value}
                          onChange={(v: any) =>
                            setCorrections({
                              ...corrections,
                              [p.id]: { ...corrections[p.id], [sid]: v },
                            })
                          }
                        />
                      ) : (
                        <Value type={slot?.value_type} value={value} />
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
            <details>
              <summary>Evidence and mapping</summary>
              <pre>
                {pretty({
                  evidence_ids: p.data.input_fact_ids,
                  result_id: p.data.result_id,
                  mapping_id: p.data.mapping_id,
                })}
              </pre>
            </details>
            {p.status === "proposed" &&
              ["accept", "reject"].map((op) => (
                <button
                  key={op}
                  onClick={() =>
                    task(async () => {
                      await request(
                        "/executions/" +
                          p.data.execution_id +
                          "/proposals/" +
                          p.id +
                          "/" +
                          op,
                        "POST",
                        {
                          expected_revision: r.data.revision,
                          decision_id: crypto.randomUUID(),
                          corrections:
                            op === "accept" ? corrections[p.id] || {} : {},
                          reason,
                        },
                      );
                      await refresh();
                      await load();
                      notify(
                        op === "accept"
                          ? "Mapped proposal accepted into canonical form/report content"
                          : "Proposal rejected; accepted content preserved",
                      );
                    })
                  }
                >
                  {op === "accept"
                    ? "Accept mapped proposal"
                    : "Reject proposal"}
                </button>
              ))}
          </article>
        ))}
      </section>
      <section className="panel">
        <h2>Actual report export</h2>
        <button
          disabled={!!job}
          onClick={() =>
            task(async () => {
              const e = await request(
                "/reports/" + report.report_id + "/render",
                "POST",
                { expected_revision: r.data.revision, preview: false },
                { "Idempotency-Key": crypto.randomUUID() },
              );
              setJob(e.id);
              notify("Report export queued in Temporal");
            })
          }
        >
          {job ? "Rendering via Temporal…" : "Generate DOCX and PDF"}
        </button>
        <p>
          Only accepted content is exported. Missing required slots and stale
          evidence block final export.
        </p>
        {exports.map((x) => (
          <article className="rt-field" key={x.id}>
            <strong>
              {x.data.preview ? "Preview" : "Accepted report export"} · revision{" "}
              {x.data.report_revision}
            </strong>
            <p>
              {x.data.renderer_version} · {x.data.generated_at}
            </p>
            {["docx", "pdf"].map((format) => (
              <button
                key={format}
                onClick={() =>
                  task(async () => {
                    const url = await artifact(
                      "/report-exports/" + x.id + "/" + format,
                    );
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "fliptype-report." + format;
                    a.click();
                    setTimeout(() => URL.revokeObjectURL(url), 1000);
                  })
                }
              >
                Download {format.toUpperCase()}
              </button>
            ))}
            <button
              onClick={() =>
                task(async () =>
                  setPdf(await artifact("/report-exports/" + x.id + "/pdf")),
                )
              }
            >
              Preview rendered PDF
            </button>
          </article>
        ))}
        {pdf && (
          <iframe title="Rendered report PDF" src={pdf} className="rt-pdf" />
        )}
      </section>
      <details className="panel">
        <summary>Source and edit history</summary>
        {state.history.map((h: any) => (
          <article key={h.id}>
            <strong>
              {h.key} · revision {h.version}
            </strong>
            <pre>{pretty(h.data)}</pre>
          </article>
        ))}
      </details>
    </div>
  );
}
