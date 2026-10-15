import { useEffect, useRef, useState } from "react";
import {
  Upload,
  Highlighter,
  Save,
  ZoomIn,
  ZoomOut,
  FileText,
} from "lucide-react";
import {
  request,
  artifact,
  pretty,
  latest,
  type Catalog,
  type RecordItem,
} from "./api";

export function DocumentWorkspace({
  catalog,
  report,
  onRun,
  refresh,
  notify,
  onExecution,
  admin,
}: any) {
  const [id, setId] = useState("");
  const doc =
    catalog.document?.find((d: RecordItem) => d.id === id) ||
    catalog.document?.[0];
  const extraction = catalog.extraction
    ?.filter((x: RecordItem) => x.data.document_id === doc?.id)
    .sort((a: RecordItem, b: RecordItem) => b.version - a.version)[0];
  const [content, setContent] = useState<any>(null);
  const [unit, setUnit] = useState(0);
  const [selected, setSelected] = useState("");
  const [start, setStart] = useState(0);
  const [end, setEnd] = useState(0);
  const [labelId, setLabelId] = useState("");
  const [typed, setTyped] = useState('""');
  const [original, setOriginal] = useState("");
  const [image, setImage] = useState("");
  const [region, setRegion] = useState<number[] | null>(null);
  const [zoom, setZoom] = useState(100);
  const [labelKey, setLabelKey] = useState("document.new_label");
  const [labelType, setLabelType] = useState("string");
  const [labelSchema, setLabelSchema] = useState('{"type":"string"}');
  const [classification, setClassification] = useState("radius_report");
  const [purpose, setPurpose] = useState("evidence");
  const down = useRef<number[] | null>(null);
  const imageRef = useRef<HTMLImageElement>(null);
  const labels = latest(catalog.label || []).filter(
    (l) => l.status === "active",
  );
  const label = labels.find((l) => l.id === labelId) || labels[0];
  const current = content?.content.pages[unit];
  const prepared = catalog.page_images?.find(
    (p: RecordItem) =>
      p.data.document_id === doc?.id &&
      p.data.document_version === doc?.version &&
      p.data.images[String(current?.page)],
  );
  useEffect(() => {
    setContent(null);
    setUnit(0);
    setSelected("");
    setRegion(null);
    if (extraction)
      request("/extractions/" + extraction.id + "/content")
        .then(setContent)
        .catch(() => {});
  }, [extraction?.id]);
  useEffect(() => {
    if (!doc) return;
    let url = "";
    artifact("/documents/" + doc.id + "/content")
      .then((u) => {
        url = u;
        setOriginal(u);
      })
      .catch(() => {});
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [doc?.id]);
  useEffect(() => {
    setImage("");
    setRegion(null);
    if (!prepared || !current?.page) return;
    let url = "";
    artifact(`/page-images/${prepared.id}/${current.page}`)
      .then((u) => {
        url = u;
        setImage(u);
      })
      .catch(() => {});
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [prepared?.id, current?.page]);
  function mark() {
    const text = window.getSelection()?.toString() || "";
    if (!text || !current) return;
    const offset = current.text.indexOf(text);
    if (offset < 0) return;
    setSelected(text);
    setStart(offset);
    setEnd(offset + text.length);
    setRegion(null);
    let value: any = text;
    if (label?.data.validation_schema.type === "integer" && /^\d+$/.test(text))
      value = Number(text);
    setTyped(pretty(value));
  }
  function coordinates(event: React.PointerEvent) {
    const r = imageRef.current!.getBoundingClientRect();
    return [
      Math.max(0, Math.min(1, (event.clientX - r.left) / r.width)),
      Math.max(0, Math.min(1, (event.clientY - r.top) / r.height)),
    ];
  }
  async function annotate() {
    if (!doc || !extraction || !label)
      throw new Error("Select document, extraction and label");
    await request("/documents/" + doc.id + "/annotations", "POST", {
      extraction_id: extraction.id,
      document_version: doc.version,
      label_id: label.id,
      unit,
      start,
      end,
      selected_evidence: selected,
      value: JSON.parse(typed),
      region,
    });
    await refresh();
    notify(
      "Document-specific annotation saved with exact source and label versions. It did not create a reusable extraction rule.",
    );
  }
  async function upload(file: File, newVersion = false) {
    const form = new FormData();
    form.append("file", file);
    if (!newVersion) {
      if (!report)
        throw new Error("Select a test report in the workbench first");
      form.append("project_id", report.project_id);
      form.append("report_id", report.report_id);
      form.append("classification", classification);
      form.append("purpose", purpose);
    }
    const d = await request(
      newVersion ? "/documents/" + doc.id + "/versions" : "/documents/upload",
      "POST",
      form,
    );
    setId(d.id);
    await refresh();
    notify(
      newVersion
        ? "New source version saved; dependent facts and drafts are marked stale"
        : "Document uploaded with its purpose and classification",
    );
  }
  return (
    <>
      <div className="section-heading">
        <div>
          <h2>Document evidence workspace</h2>
          <p>
            Selections apply only to this document/version. Classification and
            factual labels are separate.
          </p>
        </div>
        <div className="button-row">
          <select
            aria-label="Upload classification"
            value={classification}
            onChange={(e) => setClassification(e.target.value)}
          >
            {catalog.document_classification?.map((c: RecordItem) => (
              <option key={c.id} value={c.key}>
                {c.data.display_name}
              </option>
            ))}
          </select>
          <select
            aria-label="Source purpose"
            value={purpose}
            onChange={(e) => setPurpose(e.target.value)}
          >
            <option value="evidence">Production evidence</option>
            <option value="reference">Reference only / benchmark</option>
          </select>
          <label className="file-button">
            <Upload size={15} />
            Upload document
            <input
              type="file"
              accept=".pdf,.docx,.xlsx"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onRun(() => upload(f));
                e.target.value = "";
              }}
            />
          </label>
        </div>
      </div>
      <div className="document-grid">
        <aside className="panel document-list">
          <h3>Authorized documents</h3>
          {catalog.document?.map((d: RecordItem) => (
            <button
              className={"list-row " + (d.id === doc?.id ? "selected" : "")}
              key={d.id}
              onClick={() => setId(d.id)}
            >
              <FileText size={16} />
              <span>
                <strong>{d.data.filename || d.key}</strong>
                <small>
                  v{d.version} · {d.data.classification || "unclassified"} ·{" "}
                  {d.data.purpose || "evidence"}
                </small>
                <span className={"badge " + d.status}>{d.status}</span>
              </span>
            </button>
          ))}
        </aside>
        <section className="panel document-view">
          {doc ? (
            <>
              <div className="section-heading">
                <h3>
                  {doc.data.filename || "Document"} · v{doc.version}
                </h3>
                <div className="button-row">
                  <button
                    onClick={() =>
                      onRun(async () => {
                        const e = await request(
                          "/documents/" + doc.id + "/reprocess",
                          "POST",
                        );
                        await refresh();
                        onExecution(e.id);
                      })
                    }
                  >
                    Extract / reprocess
                  </button>
                  <label className="file-button">
                    New source version
                    <input
                      type="file"
                      accept=".pdf,.docx,.xlsx"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) onRun(() => upload(f, true));
                        e.target.value = "";
                      }}
                    />
                  </label>
                </div>
              </div>
              {doc.data.purpose === "reference" && (
                <div className="demo-banner">
                  Reference-only material is excluded from production source
                  rules.
                </div>
              )}
              {original && doc.data.format === "pdf" && (
                <details>
                  <summary>Original PDF (authorized document)</summary>
                  <iframe
                    title="Original document"
                    src={original}
                    className="original-view"
                  />
                </details>
              )}
              {content ? (
                <>
                  <label>
                    Evidence unit
                    <select
                      value={unit}
                      onChange={(e) => setUnit(Number(e.target.value))}
                    >
                      {content.content.pages.map((p: any, i: number) => (
                        <option key={i} value={i}>
                          {p.page
                            ? "Page " + p.page
                            : p.sheet
                              ? "Sheet " + p.sheet + " row " + p.row
                              : p.table !== undefined
                                ? "Table " + p.table
                                : "Paragraph " + p.paragraph}
                        </option>
                      ))}
                    </select>
                  </label>
                  <span className={"badge " + extraction.status}>
                    {extraction.status} · extraction v{extraction.version}
                  </span>
                  <p className="hint">
                    Select an exact text passage below to mark it as evidence.
                  </p>
                  <pre className="selectable-text" onMouseUp={mark}>
                    {current?.text}
                  </pre>
                  {current?.page && (
                    <>
                      <button
                        onClick={() =>
                          onRun(async () => {
                            const e = await request(
                              `/documents/${doc.id}/reprocess?prepare_pages=true&page=${current.page}`,
                              "POST",
                            );
                            await refresh();
                            notify(
                              "Page preparation runs through a registered Temporal activity",
                            );
                            onExecution(e.id);
                          })
                        }
                      >
                        Prepare page image for region marking
                      </button>
                      {image && (
                        <>
                          <div className="button-row">
                            <button
                              aria-label="Zoom out"
                              onClick={() =>
                                setZoom((z) => Math.max(50, z - 25))
                              }
                            >
                              <ZoomOut size={15} />
                            </button>
                            <span>{zoom}%</span>
                            <button
                              aria-label="Zoom in"
                              onClick={() =>
                                setZoom((z) => Math.min(250, z + 25))
                              }
                            >
                              <ZoomIn size={15} />
                            </button>
                          </div>
                          <div className="image-scroll">
                            <div
                              className="region-canvas"
                              style={{ width: zoom + "%" }}
                              onPointerDown={(e) => {
                                down.current = coordinates(e);
                                e.currentTarget.setPointerCapture(e.pointerId);
                              }}
                              onPointerUp={(e) => {
                                if (!down.current) return;
                                const p = coordinates(e),
                                  a = down.current;
                                setRegion([
                                  Math.min(a[0], p[0]),
                                  Math.min(a[1], p[1]),
                                  Math.max(a[0], p[0]),
                                  Math.max(a[1], p[1]),
                                ]);
                                setSelected(
                                  "Image region reference only; no environmental fact inferred",
                                );
                                down.current = null;
                              }}
                            >
                              <img
                                ref={imageRef}
                                src={image}
                                alt={"Prepared PDF page " + current.page}
                                draggable={false}
                              />
                              {[
                                ...(catalog.annotation || [])
                                  .filter(
                                    (a: RecordItem) =>
                                      a.data.document_id === doc.id &&
                                      a.data.document_version === doc.version &&
                                      a.data.location.page === current.page &&
                                      a.data.location.region,
                                  )
                                  .map(
                                    (a: RecordItem) => a.data.location.region,
                                  ),
                                ...(region ? [region] : []),
                              ].map((r: number[], i: number) => (
                                <div
                                  key={i}
                                  className="region-box"
                                  style={{
                                    left: r[0] * 100 + "%",
                                    top: r[1] * 100 + "%",
                                    width: (r[2] - r[0]) * 100 + "%",
                                    height: (r[3] - r[1]) * 100 + "%",
                                  }}
                                />
                              ))}
                            </div>
                          </div>
                          <small>
                            Coordinates are normalized to this exact
                            page/version, top-left origin; zoom does not change
                            saved geometry.
                          </small>
                        </>
                      )}
                    </>
                  )}
                </>
              ) : (
                <div className="empty">
                  No extraction yet. Use Extract / reprocess to create a real
                  Temporal job.
                </div>
              )}
            </>
          ) : (
            <div className="empty">Upload or select a document.</div>
          )}
        </section>
        <aside className="panel marking">
          <h3>
            <Highlighter size={17} />
            Assign a permitted content label
          </h3>
          <label>
            Label definition / version
            <select
              aria-label="Label definition / version"
              value={label?.id || ""}
              onChange={(e) => setLabelId(e.target.value)}
            >
              {labels.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.key} · v{l.version}
                </option>
              ))}
            </select>
          </label>
          <label>
            Exact selected evidence
            <textarea
              aria-label="Selected evidence"
              value={selected}
              readOnly
              rows={5}
            />
          </label>
          <small>
            {region
              ? "Image reference, not an established fact"
              : `Text span ${start}–${end}`}
          </small>
          <label>
            Typed value (JSON)
            <textarea
              aria-label="Annotation value"
              className="code"
              rows={5}
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
          </label>
          <button
            className="primary"
            disabled={!selected || !extraction || !label}
            onClick={() => onRun(annotate)}
          >
            <Save size={15} />
            Save document annotation
          </button>
          <h4>Document classification</h4>
          <p className="hint">
            Current: {doc?.data.classification || "unclassified"} ·{" "}
            {doc?.data.purpose || "evidence"}
          </p>
          <button
            disabled={!doc}
            onClick={() =>
              onRun(async () => {
                await request(
                  "/documents/" + doc.id + "/classification",
                  "PUT",
                  { classification, purpose },
                );
                await refresh();
                notify(
                  "Document classification saved; no factual label was inferred",
                );
              })
            }
          >
            Assign selected classification / purpose
          </button>
          <h4>Saved annotations</h4>
          {catalog.annotation
            ?.filter((a: RecordItem) => a.data.document_id === doc?.id)
            .map((a: RecordItem) => {
              const fact = catalog.fact?.find(
                (f: RecordItem) => f.id === a.data.fact_id,
              );
              return (
                <div className="annotation" key={a.id}>
                  <strong>{a.data.labels.join(", ")}</strong>
                  <small>
                    document v{a.data.document_version} · label v
                    {a.data.label_version} · {fact?.status || a.status}
                  </small>
                  <pre>{pretty(a.data.location)}</pre>
                  {fact?.status === "pending" && (
                    <button
                      onClick={() =>
                        onRun(async () => {
                          await request(
                            "/facts/" + fact.id + "/review",
                            "POST",
                            {
                              decision: "approved",
                              comment: "Verified marked source evidence",
                            },
                          );
                          await refresh();
                        })
                      }
                    >
                      Approve labeled fact
                    </button>
                  )}
                </div>
              );
            })}
        </aside>
      </div>
      <section className="panel">
        <h2>Label definitions · administrator-controlled metadata</h2>
        <div className="label-grid">
          {catalog.label?.map((l: RecordItem) => (
            <div className="annotation" key={l.id}>
              <strong>{l.key}</strong>
              <small>
                v{l.version} ·{" "}
                {l.data.data_type || l.data.validation_schema.type} · {l.status}
              </small>
              <button
                disabled={!admin}
                onClick={() =>
                  onRun(async () => {
                    await request("/labels/" + l.id + "/status", "PUT", {
                      status: l.status === "active" ? "inactive" : "active",
                    });
                    await refresh();
                  })
                }
              >
                {l.status === "active" ? "Deactivate" : "Activate"}
              </button>
            </div>
          ))}
        </div>
        <div className="form-row">
          <label>
            Label key
            <input
              value={labelKey}
              onChange={(e) => setLabelKey(e.target.value)}
            />
          </label>
          <label>
            Value type
            <select
              value={labelType}
              onChange={(e) => {
                setLabelType(e.target.value);
                setLabelSchema(pretty({ type: e.target.value }));
              }}
            >
              {["string", "integer", "number", "object", "array"].map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
        </div>
        <label>
          Validation schema
          <textarea
            className="code"
            value={labelSchema}
            onChange={(e) => setLabelSchema(e.target.value)}
          />
        </label>
        <button
          disabled={!admin}
          onClick={() =>
            onRun(async () => {
              let version =
                Math.max(
                  0,
                  ...(catalog.label || [])
                    .filter((l: RecordItem) => l.key === labelKey)
                    .map((l: RecordItem) => l.version),
                ) + 1;
              await request("/labels", "POST", {
                key: labelKey,
                version,
                data: {
                  display_name: labelKey,
                  data_type: labelType,
                  validation_schema: JSON.parse(labelSchema),
                  review_requirement: true,
                },
              });
              await refresh();
              notify(
                "Label definition version saved. Existing evidence keeps its original label version.",
              );
            })
          }
        >
          Create label definition version
        </button>
      </section>
    </>
  );
}
