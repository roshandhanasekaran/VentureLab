import { useEffect, useId, useRef, useState } from "react";
import * as echarts from "echarts/core";
import { LineChart } from "echarts/charts";
import {
  GridComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import { RotateCcw } from "lucide-react";
import { httpUrl, type Report } from "./model";
import "./scenario.css";

echarts.use([
  LineChart,
  GridComponent,
  MarkLineComponent,
  TooltipComponent,
  SVGRenderer,
]);
const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const compact = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

// Parse decimal inputs without introducing floating-point errors.
function fixed(
  value: string,
  places: number,
  maximum: number,
): bigint | undefined {
  if (!/^[0-9]+(?:\.[0-9]*)?$/.test(value) || value.length > 22) return;
  const [whole, fraction = ""] = value.split(".");
  if (fraction.length > places) return;
  const units = BigInt(whole + fraction.padEnd(places, "0"));
  if (units <= BigInt(maximum) * 10n ** BigInt(places)) return units;
}
// The Python customer model books annual gross savings to cents, HALF_UP, before accumulation.
function bookedCents(mills: bigint): bigint {
  const cents = ((mills < 0n ? -mills : mills) + 5n) / 10n;
  return mills < 0n ? -cents : cents;
}
function breakEven(outlay: bigint, annualNet: bigint): string {
  if (outlay === 0n && annualNet >= 0n) return "Immediate";
  if (annualNet <= 0n || outlay > annualNet * 10n)
    return "No payback in 10 years";
  const hundredths = (outlay * 100n + annualNet / 2n) / annualNet;
  return (Number(hundredths) / 100).toFixed(2) + " years";
}
function sourceCase(report?: Report) {
  if (report?.id !== "catalyst" || report.inputs?.currency !== "USD") return;
  const sites = report.inputs.normalised_annual_usage_by_building;
  if (!Array.isArray(sites) || !sites.length) return;
  let kwh = 0;
  for (const site of sites) {
    if (
      !site ||
      !Number.isSafeInteger(site.baseline_kwh) ||
      site.baseline_kwh < 0 ||
      !Number.isSafeInteger(site.retrofit_kwh) ||
      site.retrofit_kwh < 0
    )
      return;
    kwh += site.baseline_kwh - site.retrofit_kwh;
  }
  const tariff = String(report.inputs.electricity_tariff_usd_per_kwh);
  const installation = String(report.inputs.actual_installed_cost_usd);
  const sourceRate = fixed(tariff, 3, 10),
    sourceCost = fixed(installation, 2, 10_000_000);
  if (
    !Number.isSafeInteger(kwh) ||
    Math.abs(kwh) > 1_000_000_000 ||
    sourceRate === undefined ||
    sourceCost === undefined
  )
    return;
  return {
    kwh,
    siteCount: sites.length,
    tariff,
    installation,
    baselinePayback: breakEven(
      sourceCost,
      bookedCents(BigInt(kwh) * sourceRate),
    ),
    sourceUrl: report.sources[0] && httpUrl(report.sources[0].url),
  };
}
type SourceCase = NonNullable<ReturnType<typeof sourceCase>>;
type CashYear = { year: number; gross: number; net: number };

function ScenarioChart({ rows }: { rows: CashYear[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const seriesKey = JSON.stringify(rows);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    let chart: echarts.EChartsType | undefined;
    const data: CashYear[] = JSON.parse(seriesKey);
    function draw() {
      if (!element?.clientWidth) return;
      chart ??= echarts.init(element, undefined, { renderer: "svg" });
      chart.resize();
      const css = getComputedStyle(element);
      const color = (name: string) => css.getPropertyValue(name).trim();
      chart.setOption({
        animation: false,
        textStyle: { fontFamily: "DM Sans Variable, system-ui, sans-serif" },
        grid: { left: 53, right: 16, top: 14, bottom: 26 },
        tooltip: {
          trigger: "axis",
          renderMode: "richText",
          confine: true,
          valueFormatter: (value: number) => usd.format(value),
        },
        xAxis: {
          type: "category",
          boundaryGap: false,
          data: data.map((row) => String(row.year)),
          axisLine: { onZero: false, lineStyle: { color: color("--line") } },
          axisTick: { show: false },
          axisLabel: { interval: 0, color: color("--muted"), fontSize: 11 },
        },
        yAxis: {
          type: "value",
          splitNumber: 4,
          axisLabel: {
            color: color("--muted"),
            fontSize: 11,
            formatter: (v: number) => compact.format(v),
          },
          splitLine: { lineStyle: { color: color("--line"), type: "dashed" } },
        },
        series: [
          {
            name: "Gross energy savings",
            type: "line",
            symbol: "none",
            itemStyle: { color: color("--scenario-gross") },
            lineStyle: { width: 2, type: "dashed" },
            data: data.map((row) => row.gross),
          },
          {
            name: "Net cash",
            type: "line",
            symbol: "circle",
            symbolSize: 5,
            itemStyle: { color: color("--teal") },
            areaStyle: { opacity: 0.07, origin: 0 },
            lineStyle: { width: 3 },
            markLine: {
              silent: true,
              symbol: "none",
              label: { show: false },
              lineStyle: {
                color: color("--muted"),
                type: "solid",
                opacity: 0.75,
              },
              data: [{ yAxis: 0 }],
            },
            data: data.map((row) => row.net),
          },
        ],
      });
    }
    draw();
    const resize =
      typeof ResizeObserver === "undefined"
        ? undefined
        : new ResizeObserver(draw);
    resize?.observe(element);
    const theme = new MutationObserver(draw);
    theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => {
      resize?.disconnect();
      theme.disconnect();
      chart?.dispose();
    };
  }, [seriesKey]);
  return <div className="scenario-plot" ref={ref} aria-hidden="true" />;
}

function CashModel({ source }: { source: SourceCase }) {
  const id = useId();
  const [tariff, setTariff] = useState(source.tariff);
  const [installation, setInstallation] = useState(source.installation);
  const [fees, setFees] = useState("0");
  const rate = fixed(tariff, 3, 10);
  const cost = fixed(installation, 2, 10_000_000);
  const fee = fixed(fees, 2, 10_000_000);
  const valid = rate !== undefined && cost !== undefined && fee !== undefined;
  const rows: CashYear[] = [];
  let payback = "No payback in 10 years";
  if (valid) {
    const annualGross = bookedCents(BigInt(source.kwh) * rate);
    const annualNet = annualGross - fee;
    for (let year = 0; year <= 10; year++)
      rows.push({
        year,
        gross: Number(annualGross * BigInt(year)) / 100,
        net: Number(annualNet * BigInt(year) - cost) / 100,
      });
    payback = breakEven(cost, annualNet);
  }
  const changed =
    tariff !== source.tariff ||
    installation !== source.installation ||
    fees !== "0";
  function reset() {
    setTariff(source.tariff);
    setInstallation(source.installation);
    setFees("0");
  }
  const fields = [
    {
      label: "Electricity tariff",
      unit: "$ / kWh",
      value: tariff,
      set: setTariff,
      step: ".001",
      max: 10,
      valid: rate !== undefined,
    },
    {
      label: "Installation cost",
      unit: "$",
      value: installation,
      set: setInstallation,
      step: ".01",
      max: 10_000_000,
      valid: cost !== undefined,
    },
    {
      label: "Annual fees",
      unit: "$ / year",
      value: fees,
      set: setFees,
      step: ".01",
      max: 10_000_000,
      valid: fee !== undefined,
    },
  ];
  return (
    <section className="panel scenario" aria-labelledby={id + "-title"}>
      <header className="scenario-head">
        <div>
          <h2 id={id + "-title"}>CATALYST payback scenario</h2>
          <p>
            The study estimates {source.kwh.toLocaleString("en-US")} kWh of
            annual electricity savings across {source.siteCount} buildings.
          </p>
        </div>
        <button
          type="button"
          className="scenario-reset"
          disabled={!changed}
          onClick={reset}
        >
          <RotateCcw size={14} /> Reset assumptions
        </button>
      </header>
      <div className="scenario-fields">
        {fields.map((field, index) => (
          <div key={field.label}>
            <label htmlFor={id + index}>{field.label}</label>
            <div className="scenario-input">
              <input
                id={id + index}
                type="number"
                value={field.value}
                min="0"
                max={field.max}
                step={field.step}
                onChange={(event) => field.set(event.target.value)}
                aria-invalid={!field.valid}
                aria-describedby={
                  id +
                  "-assumptions" +
                  (!field.valid ? " " + id + "-error" : "")
                }
              />
              <span>{field.unit}</span>
            </div>
          </div>
        ))}
      </div>
      <p className="scenario-note" id={id + "-assumptions"}>
        Study tariff {"$" + source.tariff}/kWh · installed cost{" "}
        {usd.format(Number(source.installation))}. Annual fees are a scenario
        assumption. The study gives no separate monitoring fee.
      </p>
      {!valid ? (
        <p role="alert" id={id + "-error"}>
          Enter a tariff from $0 to $10 with up to three decimal places. Enter
          costs from $0 to $10 million with up to two decimal places.
        </p>
      ) : (
        <>
          <div className="scenario-results" aria-live="polite">
            <div>
              <span>Simple cash break-even</span>
              <strong>{payback}</strong>
            </div>
            <div>
              <span>Year 10 net cash</span>
              <strong>{usd.format(rows[10].net)}</strong>
            </div>
          </div>
          <figure
            className="scenario-figure"
            aria-label="Ten-year cumulative cash chart. Annual values are available in the table."
          >
            <figcaption>
              <b>Cumulative cash · USD</b>
              <span className="scenario-keys">
                <i className="scenario-key-gross" />
                Gross energy savings
                <i className="scenario-key-net" />
                Net cash
              </span>
            </figcaption>
            <ScenarioChart rows={rows} />
            <p className="scenario-axis">Years from installation</p>
          </figure>
          <details className="scenario-table">
            <summary>Annual cash values</summary>
            <table>
              <caption className="sr-only">
                Cumulative, undiscounted USD by year
              </caption>
              <thead>
                <tr>
                  <th scope="col">Year</th>
                  <th scope="col">Gross energy savings</th>
                  <th scope="col">Net cash</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.year}>
                    <th scope="row">{row.year}</th>
                    <td>{usd.format(row.gross)}</td>
                    <td>{usd.format(row.net)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
      <p className="scenario-method">
        Energy-only payback at the study tariff and cost is{" "}
        {source.baselinePayback.toLowerCase()}. Net cash deducts installation
        and annual fees, with constant prices and smooth accrual. NREL reported
        payback in year five using lifecycle timing, a 3% real discount rate and
        a $14,000 replacement at year 7.5.
        {source.sourceUrl && (
          <>
            {" "}
            <a href={source.sourceUrl}>NREL field report</a>
          </>
        )}
      </p>
    </section>
  );
}

export function Scenario({ catalyst }: { catalyst: Report | undefined }) {
  const source = sourceCase(catalyst);
  if (!source)
    return (
      <section className="panel scenario">
        <h2>CATALYST payback scenario</h2>
        <p className="scenario-note">
          Load the CATALYST case with its energy, tariff and installation inputs
          to run this scenario.
        </p>
      </section>
    );
  return <CashModel key={JSON.stringify(source)} source={source} />;
}
export default Scenario;
