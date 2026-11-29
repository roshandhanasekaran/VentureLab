import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import { categories, colors, counts, labels, type Report } from "./model";

echarts.use([BarChart, GridComponent, TooltipComponent, SVGRenderer]);

export function ComparisonChart({
  reports,
  dark,
}: {
  reports: Report[];
  dark: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const grouped = new Map<string, Report["comparisons"]>();
  for (const c of reports)
    grouped.set(c.product, [
      ...(grouped.get(c.product) || []),
      ...c.comparisons,
    ]);
  const data = [...grouped]
    .map(([name, rows]) => ({ name, count: counts(rows), total: rows.length }))
    .sort((a, b) => b.total - a.total || a.name.localeCompare(b.name))
    .slice(0, 6);
  const key = JSON.stringify(data);
  useEffect(() => {
    if (!ref.current || !ref.current.clientWidth) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    const values = JSON.parse(key) as typeof data;
    function render() {
      const compact = (ref.current?.clientWidth || 600) < 450;
      const ink = dark ? "#b0c4c5" : "#4c6065";
      chart.setOption({
        animation: false,
        textStyle: { fontFamily: "Inter, system-ui, sans-serif" },
        grid: { left: compact ? 82 : 142, right: 24, top: 8, bottom: 26 },
        tooltip: {
          trigger: "axis",
          renderMode: "richText",
          axisPointer: { type: "shadow" },
        },
        xAxis: {
          type: "value",
          minInterval: 1,
          splitNumber: 4,
          axisLabel: { color: ink, fontSize: 12 },
          splitLine: {
            lineStyle: { color: dark ? "#31434a" : "#dce3df", type: "dashed" },
          },
          axisLine: { show: false },
        },
        yAxis: {
          type: "category",
          inverse: true,
          data: values.map((x) => x.name),
          axisTick: { show: false },
          axisLine: { show: false },
          axisLabel: {
            color: ink,
            fontSize: 12,
            fontWeight: 500,
            width: compact ? 72 : 130,
            overflow: "truncate",
            margin: 9,
          },
        },
        series: categories.map((c) => ({
          type: "bar",
          name: labels[c],
          stack: "figures",
          barMaxWidth: 19,
          itemStyle: { color: colors[c] },
          data: values.map((row) => row.count[c]),
        })),
      });
    }
    render();
    const resized = new ResizeObserver(() => {
      chart.resize();
      render();
    });
    resized.observe(ref.current);
    return () => {
      resized.disconnect();
      chart.dispose();
    };
  }, [key, dark]);
  if (!data.length || !data.some((row) => row.total))
    return <p className="empty">No comparisons in this run.</p>;
  return (
    <>
      <div
        ref={ref}
        style={{ height: Math.max(180, data.length * 39 + 40) }}
        aria-hidden="true"
      />
      <ul className="sr-only" aria-label="Comparison counts by product">
        {data.map((x) => (
          <li key={x.name}>
            {x.name}.{" "}
            {categories.map((c) => x.count[c] + " " + labels[c]).join(", ")}
          </li>
        ))}
      </ul>
      <div className="legend">
        {categories.map((c) => (
          <span key={c}>
            <i style={{ background: colors[c] }} />
            {labels[c]}
          </span>
        ))}
      </div>
    </>
  );
}
