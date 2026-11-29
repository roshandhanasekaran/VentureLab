import { afterEach, expect, test } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { Scenario } from "./Scenario";
import type { Report } from "./model";

afterEach(cleanup);
const catalyst: Report = {
  id: "catalyst",
  product: "CATALYST",
  period: "2013",
  comparisons: [],
  limitations: [],
  sources: [],
  inputs: {
    currency: "USD",
    electricity_tariff_usd_per_kwh: "0.425",
    actual_installed_cost_usd: 166624,
    normalised_annual_usage_by_building: [
      { baseline_kwh: 627061, retrofit_kwh: 530564 },
      { baseline_kwh: 23185, retrofit_kwh: 21658 },
      { baseline_kwh: 38612, retrofit_kwh: 36809 },
    ],
  },
};
function set(label: string, value: string) {
  fireEvent.change(screen.getByRole("spinbutton", { name: label }), {
    target: { value },
  });
}
test("starts with the matched source inputs and cumulative cash from installation", () => {
  render(<Scenario catalyst={catalyst} />);
  expect(screen.getByText("3.93 years")).toBeTruthy();
  fireEvent.click(screen.getByText("Annual cash values"));
  const table = screen.getByRole("table");
  expect(within(table).getAllByRole("row")).toHaveLength(12);
  expect(within(table).getByText("-$166,624.00")).toBeTruthy();
  expect(within(table).getByText("$42,426.48")).toBeTruthy();
  expect(within(table).getByText("$424,264.80")).toBeTruthy();
  expect(within(table).getByText("$257,640.80")).toBeTruthy();
});
test("recomputes payback for changed tariff, annual fee and installation", () => {
  render(<Scenario catalyst={catalyst} />);
  set("Electricity tariff", "0.500");
  expect(screen.getByText("3.34 years")).toBeTruthy();
  set("Annual fees", "10000");
  expect(screen.getByText("4.17 years")).toBeTruthy();
  set("Installation cost", "100000");
  expect(screen.getByText("2.51 years")).toBeTruthy();
  set("Annual fees", "60000");
  expect(screen.getByText("No payback in 10 years")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Reset assumptions" }));
  expect(screen.getByText("3.93 years")).toBeTruthy();
});
test("withholds calculations for invalid inputs, and handles absent data", () => {
  const view = render(<Scenario catalyst={undefined} />);
  expect(screen.queryByRole("spinbutton")).toBeNull();
  view.rerender(<Scenario catalyst={catalyst} />);
  set("Electricity tariff", "");
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(screen.queryByText("Year 10 net cash")).toBeNull();
  set("Electricity tariff", "0");
  expect(screen.getByText("No payback in 10 years")).toBeTruthy();
});
