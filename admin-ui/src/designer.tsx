import { useCallback, useEffect, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  Handle,
  Position,
  addEdge,
  applyNodeChanges,
  applyEdgeChanges,
  type Node,
  type Edge,
  type Connection,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Copy,
  Plus,
  Trash2,
  Save,
  CheckCircle,
  UploadCloud,
  ArrowRight,
} from "lucide-react";
import { request, pretty, type RecordItem, type Catalog } from "./api";

type ActivityData = {
  label: string;
  activity: any;
  registry: any;
  selected?: boolean;
};
function ActivityNode({ data }: any) {
  const control = data.activity.type.startsWith("control.");
  return (
    <div className={"activity-node " + (control ? "control-node" : "")}>
      <Handle type="target" position={Position.Left} />
      <small>{data.activity.type.split(".")[0].toUpperCase()}</small>
      <strong>{data.activity.id}</strong>
      <span>{data.activity.type}</span>
      {control && data.activity.type === "control.condition" ? (
        <>
          <Handle
            id="true"
            type="source"
            position={Position.Right}
            style={{ top: "35%" }}
          />
          <Handle
            id="false"
            type="source"
            position={Position.Right}
            style={{ top: "75%" }}
          />
          <div className="branch-label">true / false</div>
        </>
      ) : (
        <Handle type="source" position={Position.Right} />
      )}
    </div>
  );
}
const nodeTypes = { activity: ActivityNode };
export function nodeFromActivity(
  activity: any,
  index: number,
): Node<ActivityData> {
  return {
    id: activity.id,
    type: "activity",
    position:
      activity.position && Object.keys(activity.position).length
        ? activity.position
        : { x: index * 250 + 40, y: 150 },
    data: { label: activity.id, activity, registry: null },
  };
}
export function toDefinition(base: any, nodes: Node[], edges: Edge[]) {
  return {
    ...base,
    schema_version: 2,
    activities: nodes.map((n) => ({
      ...(n.data.activity as object),
      position: n.position,
    })),
    connections: edges.map((e) => ({
      from: e.source,
      to: e.target,
      ...(e.sourceHandle ? { when: e.sourceHandle === "true" } : {}),
    })),
  };
}
export function Designer({
  workflow,
  catalog,
  onChanged,
  notify,
}: {
  workflow: RecordItem;
  catalog: Catalog;
  onChanged: (id?: string) => Promise<unknown>;
  notify: (s: string) => void;
}) {
  const [definition, setDefinition] = useState<any>(workflow.data);
  const [nodes, setNodes] = useState<Node[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [selected, setSelected] = useState<string>("");
  const [library, setLibrary] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [config, setConfig] = useState("{}");
  const [saving, setSaving] = useState(false);
  const load = useCallback((record: RecordItem) => {
    setDefinition(record.data);
    setNodes(record.data.activities.map(nodeFromActivity));
    setEdges(
      record.data.connections.map((c: any, i: number) => ({
        id: "e" + i,
        source: c.from,
        target: c.to,
        sourceHandle:
          c.when === undefined || c.when === null ? undefined : String(c.when),
        label:
          c.when === undefined || c.when === null ? undefined : String(c.when),
        animated: false,
      })),
    );
    setSelected("");
    setError("");
  }, []);
  useEffect(() => {
    load(workflow);
  }, [workflow.id, load]);
  useEffect(() => {
    request("/activities")
      .then(setLibrary)
      .catch((e) => setError(e.message));
  }, []);
  const setConfiguration = (value: any) => {
    update({ config: value });
    setConfig(pretty(value));
  };
  const selectedNode = nodes.find((n) => n.id === selected);
  const selectedActivity: any = selectedNode?.data.activity;
  const select = (id: string) => {
    setSelected(id);
    const n = nodes.find((n) => n.id === id);
    setConfig(pretty((n?.data.activity as any)?.config || {}));
  };
  const update = (changes: any) =>
    setNodes((previous) =>
      previous.map((n) =>
        n.id === selected
          ? {
              ...n,
              data: {
                ...n.data,
                activity: { ...(n.data.activity as object), ...changes },
              },
            }
          : n,
      ),
    );
  const insert = (type: any) => {
    let id = type.type.split(".").pop() + "-" + crypto.randomUUID().slice(0, 5);
    const activity = {
      id,
      type: type.type,
      version: type.version,
      config: {},
      inputs: {},
    };
    setNodes((previous) => [
      ...previous,
      nodeFromActivity(activity, previous.length),
    ]);
    setSelected(id);
    setConfig("{}");
  };
  async function save() {
    if (workflow.status !== "draft")
      throw new Error("Duplicate this published version before editing");
    setSaving(true);
    try {
      let parsed = JSON.parse(config);
      if (selected) update({ config: parsed });
      let current = nodes.map((n) =>
        n.id === selected
          ? {
              ...n,
              data: {
                ...n.data,
                activity: { ...(n.data.activity as object), config: parsed },
              },
            }
          : n,
      );
      let data = toDefinition(definition, current, edges);
      const result = await request("/workflows/" + workflow.id, "PUT", {
        key: workflow.key,
        version: workflow.version,
        data,
      });
      setDefinition(result.data);
      await onChanged();
      notify("Draft saved in the backend");
      return result;
    } catch (e: any) {
      setError(e.message);
      throw e;
    } finally {
      setSaving(false);
    }
  }
  async function validate() {
    try {
      await save();
      await request("/workflows/" + workflow.id + "/validate", "POST");
      setError("");
      notify(
        "Plan validated: supported graph, typed mappings and configuration",
      );
    } catch (e: any) {
      setError(e.message);
    }
  }
  async function publish() {
    try {
      await save();
      await request("/workflows/" + workflow.id + "/publish", "POST");
      await onChanged();
      notify(
        "Immutable workflow version published. Activate its button binding separately.",
      );
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <div className="designer-shell">
      <div className="toolbar">
        <div>
          <strong>{workflow.data.name}</strong>
          <span className={"badge " + workflow.status}>
            v{workflow.version} · {workflow.status}
          </span>
        </div>
        <div className="button-row">
          <button
            onClick={async () => {
              try {
                const copy = await request(
                  "/workflows/" + workflow.id + "/duplicate",
                  "POST",
                );
                await onChanged(copy.id);
              } catch (e: any) {
                setError(e.message);
              }
            }}
          >
            <Copy size={15} />
            Duplicate to draft
          </button>
          {workflow.status === "draft" && (
            <>
              <button onClick={() => save().catch(() => {})} disabled={saving}>
                <Save size={15} />
                Save draft
              </button>
              <button onClick={validate}>
                <CheckCircle size={15} />
                Validate
              </button>
              <button className="primary" onClick={publish}>
                <UploadCloud size={15} />
                Publish version
              </button>
            </>
          )}
        </div>
      </div>
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      <div className="designer-grid">
        <aside className="library">
          <h3>Activity library</h3>
          <p>Execution edges and input mappings are configured separately.</p>
          {library.map((type) => (
            <button
              className="library-item"
              key={type.type}
              onClick={() => insert(type)}
              disabled={workflow.status !== "draft"}
            >
              <Plus size={13} />
              <span>{type.type}</span>
            </button>
          ))}
        </aside>
        <div className="canvas" data-testid="workflow-canvas">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={(changes) =>
              setNodes((ns) => applyNodeChanges(changes, ns))
            }
            onEdgesChange={(changes) =>
              setEdges((es) => applyEdgeChanges(changes, es))
            }
            onConnect={(connection: Connection) =>
              setEdges((es) =>
                addEdge(
                  {
                    ...connection,
                    label: connection.sourceHandle || undefined,
                  },
                  es,
                ),
              )
            }
            onNodeClick={(_, node) => select(node.id)}
            nodesDraggable={workflow.status === "draft"}
            nodesConnectable={workflow.status === "draft"}
            deleteKeyCode={
              workflow.status === "draft" ? ["Backspace", "Delete"] : null
            }
            fitView
          >
            <Background gap={22} color="#d4dedc" />
            <Controls />
            <MiniMap />
          </ReactFlow>
        </div>
        <aside className="properties">
          <h3>
            {selectedActivity ? "Node properties" : "Workflow properties"}
          </h3>
          {selectedActivity ? (
            <>
              <label>
                Stable node ID
                <input value={selectedActivity.id} readOnly />
              </label>
              <label>
                Type / implementation
                <input
                  value={
                    selectedActivity.type + " @ " + selectedActivity.version
                  }
                  readOnly
                />
              </label>
              <h4>Typed input mappings</h4>
              {Object.entries(
                library.find((t) => t.type === selectedActivity.type)?.inputs ||
                  {},
              ).map(([port, details]: any) => (
                <label key={port}>
                  {port} <small>{details.type}</small>
                  <input
                    aria-label={"mapping " + port}
                    list={"references-" + port}
                    value={selectedActivity.inputs?.[port] || ""}
                    placeholder="steps.node.output or input.key"
                    onChange={(e) =>
                      update({
                        inputs: {
                          ...selectedActivity.inputs,
                          [port]: e.target.value,
                        },
                      })
                    }
                    disabled={workflow.status !== "draft"}
                  />
                  <datalist id={"references-" + port}>
                    {Object.entries(definition.input_schema?.properties || {})
                      .filter(
                        ([, v]: any) =>
                          details.type === "any" || v.type === details.type,
                      )
                      .map(([key]) => (
                        <option key={key} value={"input." + key} />
                      ))}
                    {nodes
                      .filter((n) => n.id !== selected)
                      .flatMap((n) =>
                        Object.entries(
                          library.find(
                            (t) => t.type === (n.data.activity as any).type,
                          )?.outputs || {},
                        )
                          .filter(
                            ([, v]: any) =>
                              details.type === "any" || v.type === details.type,
                          )
                          .map(([key]) => (
                            <option
                              key={n.id + key}
                              value={"steps." + n.id + "." + key}
                            />
                          )),
                      )}
                  </datalist>
                </label>
              ))}
              <p className="hint">
                A connected line does not populate these mappings.
              </p>
              <h4>Configuration</h4>
              {selectedActivity.type === "ai.execute_prompt" && (
                <label>
                  Published prompt
                  <select
                    value={selectedActivity.config.prompt_id || ""}
                    onChange={(e) => {
                      const cfg = { prompt_id: e.target.value };
                      update({ config: cfg });
                      setConfig(pretty(cfg));
                    }}
                  >
                    <option value="">Select prompt version</option>
                    {catalog.prompt
                      ?.filter((p) => p.status === "published")
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.key} · v{p.version}
                        </option>
                      ))}
                  </select>
                </label>
              )}
              {selectedActivity.type === "facts.extract_table" && (
                <label>
                  Extraction schema
                  <select
                    value={selectedActivity.config.schema_id || ""}
                    onChange={(e) => {
                      const cfg = { schema_id: e.target.value };
                      update({ config: cfg });
                      setConfig(pretty(cfg));
                    }}
                  >
                    <option value="">Select schema version</option>
                    {catalog.extraction_schema?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.key} · v{p.version}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {selectedActivity.type === "facts.assign_labels" && (
                <div>
                  <h4>Field → label mappings</h4>
                  {(selectedActivity.config.mappings || []).map(
                    (mapping: any, index: number) => (
                      <div key={index}>
                        <label>
                          Source field
                          <input
                            value={mapping.source_field}
                            onChange={(e) =>
                              setConfiguration({
                                ...selectedActivity.config,
                                mappings: selectedActivity.config.mappings.map(
                                  (m: any, i: number) =>
                                    i === index
                                      ? { ...m, source_field: e.target.value }
                                      : m,
                                ),
                              })
                            }
                          />
                        </label>
                        <label>
                          Registered label version
                          <select
                            value={
                              catalog.label?.find(
                                (l) =>
                                  l.key === mapping.target_label &&
                                  l.version === (mapping.target_version || 1),
                              )?.id || ""
                            }
                            onChange={(e) => {
                              const l = catalog.label.find(
                                (l) => l.id === e.target.value,
                              );
                              if (l)
                                setConfiguration({
                                  ...selectedActivity.config,
                                  mappings:
                                    selectedActivity.config.mappings.map(
                                      (m: any, i: number) =>
                                        i === index
                                          ? {
                                              ...m,
                                              target_label: l.key,
                                              target_version: l.version,
                                              target_label_id: l.id,
                                            }
                                          : m,
                                    ),
                                });
                            }}
                          >
                            <option value="">Select label</option>
                            {catalog.label
                              ?.filter((l) => l.status === "active")
                              .map((l) => (
                                <option key={l.id} value={l.id}>
                                  {l.key} · v{l.version}
                                </option>
                              ))}
                          </select>
                        </label>
                      </div>
                    ),
                  )}
                  <button
                    onClick={() =>
                      setConfiguration({
                        ...selectedActivity.config,
                        mappings: [
                          ...(selectedActivity.config.mappings || []),
                          {
                            source_field: "",
                            target_label: "",
                            target_version: 1,
                          },
                        ],
                      })
                    }
                  >
                    Add label mapping
                  </button>
                </div>
              )}
              {Object.entries(
                library.find((t) => t.type === selectedActivity.type)
                  ?.configuration_schema?.properties || {},
              )
                .filter(
                  ([, spec]: any) =>
                    ["string", "integer", "boolean"].includes(spec.type) ||
                    spec.enum,
                )
                .filter(([key]) => !["prompt_id", "schema_id"].includes(key))
                .map(([key, spec]: any) => (
                  <label key={key}>
                    {key}
                    {spec.enum ? (
                      <select
                        value={selectedActivity.config[key] || spec.enum[0]}
                        onChange={(e) =>
                          setConfiguration({
                            ...selectedActivity.config,
                            [key]: e.target.value,
                          })
                        }
                      >
                        {spec.enum.map((v: any) => (
                          <option key={String(v)} value={v}>
                            {String(v)}
                          </option>
                        ))}
                      </select>
                    ) : spec.type === "boolean" ? (
                      <input
                        type="checkbox"
                        checked={!!selectedActivity.config[key]}
                        onChange={(e) =>
                          setConfiguration({
                            ...selectedActivity.config,
                            [key]: e.target.checked,
                          })
                        }
                      />
                    ) : (
                      <input
                        type={spec.type === "integer" ? "number" : "text"}
                        value={selectedActivity.config[key] ?? ""}
                        min={spec.minimum}
                        max={spec.maximum}
                        onChange={(e) =>
                          setConfiguration({
                            ...selectedActivity.config,
                            [key]:
                              spec.type === "integer"
                                ? Number(e.target.value)
                                : e.target.value,
                          })
                        }
                      />
                    )}
                  </label>
                ))}
              <textarea
                aria-label="Activity configuration"
                className="code"
                rows={12}
                value={config}
                onChange={(e) => setConfig(e.target.value)}
                onBlur={() => {
                  try {
                    update({ config: JSON.parse(config) });
                    setError("");
                  } catch {
                    setError(
                      "Node " + selected + ": configuration must be valid JSON",
                    );
                  }
                }}
                disabled={workflow.status !== "draft"}
              />
              <details>
                <summary>Registered configuration schema</summary>
                <pre>
                  {pretty(
                    library.find((t) => t.type === selectedActivity.type)
                      ?.configuration_schema,
                  )}
                </pre>
              </details>
              <h4>Output ports</h4>
              {Object.entries(
                library.find((t) => t.type === selectedActivity.type)
                  ?.outputs || {},
              ).map(([key, value]: any) => (
                <div className="port" key={key}>
                  <ArrowRight size={12} />
                  {key}
                  <small>{value.type}</small>
                </div>
              ))}
              <div className="button-row">
                <button
                  disabled={workflow.status !== "draft"}
                  onClick={() => {
                    const copy = {
                      ...selectedActivity,
                      id:
                        selectedActivity.id +
                        "-" +
                        crypto.randomUUID().slice(0, 4),
                    };
                    setNodes((n) => [...n, nodeFromActivity(copy, n.length)]);
                  }}
                >
                  <Copy size={14} />
                  Duplicate
                </button>
                <button
                  className="danger"
                  disabled={workflow.status !== "draft"}
                  onClick={() => {
                    setNodes((n) => n.filter((x) => x.id !== selected));
                    setEdges((e) =>
                      e.filter(
                        (x) => x.source !== selected && x.target !== selected,
                      ),
                    );
                    setSelected("");
                  }}
                >
                  <Trash2 size={14} />
                  Delete
                </button>
              </div>
            </>
          ) : (
            <>
              <label>
                Name
                <input
                  value={definition.name}
                  onChange={(e) =>
                    setDefinition({ ...definition, name: e.target.value })
                  }
                />
              </label>
              <label>
                Input contract
                <input value={definition.input_contract || ""} readOnly />
              </label>
              <label>
                Output contract
                <input value={definition.output_contract || ""} readOnly />
              </label>
              <label>
                Declared workflow outputs
                <textarea
                  className="code"
                  defaultValue={pretty(definition.outputs)}
                  onBlur={(e) => {
                    try {
                      setDefinition({
                        ...definition,
                        outputs: JSON.parse(e.target.value),
                      });
                    } catch {
                      setError("Workflow outputs must be JSON mappings");
                    }
                  }}
                />
              </label>
              <p>
                Click a node to configure its typed inputs, output ports and
                registered properties. Conditions require true and false edges;
                cycles and parallel execution are rejected by the server.
              </p>
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
