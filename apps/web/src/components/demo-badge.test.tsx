import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DemoBadge, PaidApiBadge } from "./demo-badge";

describe("fixture labelling", () => {
  it("shows a persistent DEMO / FIXTURE badge", () => {
    render(<DemoBadge show />);
    expect(screen.getByRole("status", { name: "DEMO / FIXTURE" })).toBeInTheDocument();
  });

  it("hides the badge for ordinary records", () => {
    render(<DemoBadge show={false} />);
    expect(screen.queryByRole("status", { name: "DEMO / FIXTURE" })).not.toBeInTheDocument();
  });

  it("reads the paid API badge from the capability flag", () => {
    const { rerender } = render(<PaidApiBadge enabled={false} />);
    expect(screen.getByRole("status", { name: "Paid API off" })).toBeInTheDocument();
    rerender(<PaidApiBadge enabled />);
    expect(screen.getByRole("status", { name: "Paid API on" })).toBeInTheDocument();
  });
});
