import React from "react";
import { render, screen, cleanup } from "@testing-library/react";
import { afterEach, describe, it, expect } from "vitest";
import { CountsTable } from "./evidence";
afterEach(cleanup);
describe("count evidence presentation", () => {
  it("shows explicit zero independently from unknown values without inventing totals", () => {
    render(
      <CountsTable
        value={{
          columns: ["Near", "Far"],
          rows: [{ database: "UST", counts: { Near: 0, Far: null } }],
          missing_data: ["UST / Far is unreadable"],
        }}
      />,
    );
    expect(screen.getByRole("cell", { name: "0" })).toBeTruthy();
    expect(screen.getByText("Missing / unreadable")).toBeTruthy();
    expect(screen.getByText("UST / Far is unreadable")).toBeTruthy();
    expect(screen.getByText(/not unique-property totals/)).toBeTruthy();
  });
});
