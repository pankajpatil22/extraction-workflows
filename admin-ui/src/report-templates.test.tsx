import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import {
  resolvedStyles,
  ValueEditor,
  ProfessionalReport,
} from "./report-templates";
describe("Report presentation and canonical values", () => {
  it("inherits styles without replacing unspecified typography", () => {
    const s = resolvedStyles([
      { style_id: "body", font_family: "Arial", font_size_pt: 11 },
      {
        style_id: "heading",
        based_on: "body",
        font_size_pt: 18,
        font_weight: "bold",
      },
    ]);
    expect(s.heading.font_family).toBe("Arial");
    expect(s.heading.font_size_pt).toBe(18);
    expect(s.body.font_size_pt).toBe(11);
  });
  it("edits explicit zeros and unknown table values separately", () => {
    const change = vi.fn();
    render(
      <ValueEditor
        type="table"
        value={{
          columns: ["Near"],
          rows: [{ database: "UST", counts: { Near: 0 } }],
        }}
        onChange={change}
      />,
    );
    const input = screen.getByLabelText("UST Near");
    expect((input as HTMLInputElement).value).toBe("0");
    fireEvent.change(input, { target: { value: "" } });
    expect(change.mock.calls[0][0].rows[0].counts.Near).toBeNull();
  });
});

vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>();
  return { ...actual, request: vi.fn() };
});
import { request } from "./api";
it("preserves dirty metadata on refresh and submits its original report revision", async () => {
  let revision = 1;
  const mocked = vi.mocked(request);
  mocked.mockImplementation(
    async (path: string, method?: string, body?: any) => {
      if (path.endsWith("/content"))
        return {
          report: { data: { title: "Test", revision } },
          template: {
            data: { name: "Test layout", slots: [], fields: [] },
            version: 1,
          },
          content: {},
          history: [],
        };
      if (method === "PATCH") return {};
      return [];
    },
  );
  const props = {
    report: { id: "r", report_id: "r", data: { revision: 1 } },
    task: (f: any) => f(),
    notify: vi.fn(),
    refresh: vi.fn(async () => {}),
  };
  const ui = render(<ProfessionalReport {...props} />);
  const input = await screen.findByLabelText("prepared for");
  fireEvent.change(input, { target: { value: "Unsaved client edit" } });
  revision = 2;
  ui.rerender(
    <ProfessionalReport
      {...props}
      report={{ ...props.report, data: { revision: 2 } }}
    />,
  );
  await waitFor(() =>
    expect(screen.getByText(/report revision 2/)).toBeTruthy(),
  );
  expect(
    (screen.getByLabelText("prepared for") as HTMLInputElement).value,
  ).toBe("Unsaved client edit");
  fireEvent.click(screen.getByRole("button", { name: "Save report metadata" }));
  await waitFor(() =>
    expect(
      mocked.mock.calls.some(
        ([path, method, body]: any) =>
          path === "/reports/r/metadata" &&
          method === "PATCH" &&
          body.expected_revision === 1 &&
          body.values.prepared_for === "Unsaved client edit",
      ),
    ).toBe(true),
  );
});
