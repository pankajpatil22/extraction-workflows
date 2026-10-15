import { describe, it, expect, vi, beforeEach } from "vitest";
import { latest, canEdit, request, setToken } from "./api";
import { nodeFromActivity, toDefinition } from "./designer";

describe("designer persistence contracts", () => {
  it("keeps execution edges separate from explicitly typed data mappings", () => {
    const a = {
      id: "source",
      type: "document.resolve_source",
      version: "1.0.0",
      config: {},
      inputs: {},
      position: { x: 30, y: 40 },
    };
    const b = {
      id: "extract",
      type: "document.ensure_extraction",
      version: "1.0.0",
      config: {},
      inputs: { document_id: "steps.source.document_id" },
    };
    const nodes = [nodeFromActivity(a, 0), nodeFromActivity(b, 1)];
    const result = toDefinition(
      { name: "draft", outputs: { artifact: "steps.extract.extraction_id" } },
      nodes,
      [{ id: "edge", source: "source", target: "extract" }],
    );
    expect(result.activities[1].inputs.document_id).toBe(
      "steps.source.document_id",
    );
    expect(result.activities[0].position).toEqual({ x: 30, y: 40 });
    expect(result.connections).toEqual([{ from: "source", to: "extract" }]);
    const empty = toDefinition(
      {},
      [nodes[0], nodeFromActivity({ ...b, inputs: {} }, 1)],
      [{ id: "edge", source: "source", target: "extract" }],
    );
    expect(empty.activities[1].inputs).toEqual({});
  });
  it("serializes explicit true/false branch handles", () => {
    const edges = [
      { id: "t", source: "branch", target: "yes", sourceHandle: "true" },
      { id: "f", source: "branch", target: "no", sourceHandle: "false" },
    ];
    expect(toDefinition({}, [], edges).connections).toEqual([
      { from: "branch", to: "yes", when: true },
      { from: "branch", to: "no", when: false },
    ]);
  });
  it("keeps tenant/global versions distinct and does not grant organization admins platform permissions", () => {
    const common = {
      kind: "workflow",
      project_id: "",
      report_id: "",
      status: "draft",
      data: {},
      created_at: "",
    };
    const records = [
      {
        ...common,
        id: "a",
        organization_id: "tenant",
        key: "plan",
        version: 1,
      },
      {
        ...common,
        id: "b",
        organization_id: "tenant",
        key: "plan",
        version: 2,
      },
      {
        ...common,
        id: "g",
        organization_id: "__global__",
        key: "plan",
        version: 1,
      },
    ];
    expect(latest(records).map((r) => r.id)).toEqual(["b", "g"]);
    expect(canEdit("organization_admin")).toBe(false);
    expect(canEdit("professional")).toBe(false);
    expect(canEdit("platform_admin")).toBe(true);
  });
});

describe("real API client", () => {
  beforeEach(() => {
    setToken("");
    vi.restoreAllMocks();
  });
  it("submits requests to the backend and surfaces revision conflicts", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue({
        ok: false,
        json: async () => ({ detail: "Report changed" }),
      });
    vi.stubGlobal("fetch", fetch);
    await expect(
      request("/results/id/accept", "POST", { expected_report_revision: 1 }),
    ).rejects.toThrow("Report changed");
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/results/id/accept");
  });
  it("carries the supplied bearer token without inventing identity in the browser", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue({
        ok: true,
        json: async () => ({ status: "queued" }),
      });
    vi.stubGlobal("fetch", fetch);
    setToken("unit-test-token");
    await request("/actions");
    expect(fetch.mock.calls[0][1].headers.Authorization).toBe(
      "Bearer unit-test-token",
    );
  });
});
