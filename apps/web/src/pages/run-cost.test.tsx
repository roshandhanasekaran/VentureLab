import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { RunCost } from "./run-cost";

it("shows settled and held USD separately at provider precision and keeps native usage unmetered", () => {
  const props = { mode: "api", workflow: "example" };
  const { rerender } = render(
    <RunCost
      run={{
        ...props,
        api_cost: {
          known_usd: "0.0000000240",
          reserved_usd: "17.1000000000",
          uncertain_requests: 1,
        },
      }}
    />,
  );
  expect(screen.getByText("Known charges USD 0.000000024")).toBeVisible();
  expect(screen.getByText("Reserved USD 17.10")).toBeVisible();
  expect(
    screen.getByText("1 request has an unconfirmed charge."),
  ).toBeVisible();
  rerender(<RunCost run={{ ...props, mode: "assisted" }} />);
  expect(
    screen.getByText("Native subscription usage is unmetered."),
  ).toBeVisible();
  expect(screen.queryByText(/USD/)).toBeNull();
  rerender(<RunCost run={props} />);
  expect(screen.getByText("Historical API cost unavailable.")).toBeVisible();
});
