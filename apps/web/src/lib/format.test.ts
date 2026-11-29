import { describe, expect, it } from "vitest";
import { london } from "./format";

describe("london", () => {
  it("uses an en-GB London clock and does not append a GMT offset", () => {
    const rendered = london("2026-11-29T00:30:00Z");
    expect(rendered).toMatch(/29 Nov 2026/);
    expect(rendered).not.toMatch(/GMT/);
    expect(rendered).toMatch(/00:30/);
  });
});
