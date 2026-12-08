import { useMemo } from "react";
import {
  Area, Bar, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { fmt, parseT, shortDate, ts } from "../format";
import type { BarsVisual, Format, TimeseriesVisual, Visual } from "../types";
import { Card } from "./bits";

const INK = ["#14181d", "#5a6470", "#8a939d"];
const MARK = { high: "#b42318", incident: "#b42318", medium: "#94600a", low: "#5a6470" } as Record<string, string>;

export function VisualCard({ v }: { v: Visual }) {
  if (v.kind === "timeseries") return <Timeseries v={v} />;
  if (v.kind === "bars") return <Bars v={v} />;
  return null;
}

export function Timeseries({ v, height = 260 }: { v: TimeseriesVisual; height?: number }) {
  const data = useMemo(() => v.points.map((p) => ({ ...p, _t: parseT(String(p.t)) })), [v.points]);
  const fmts = Object.fromEntries(v.series.map((s) => [s.key, s.format])) as Record<string, Format>;
  const right = v.series.some((s) => s.axis === "right");
  const marks = useMemo(() => v.markers.map((m) => ({ ...m, _t: parseT(m.t) })), [v.markers]);
  if (!data.length) return null;
  const leftFmt = v.series.find((s) => s.axis === "left")?.format ?? "number";
  const rightFmt = v.series.find((s) => s.axis === "right")?.format ?? "number";
  return (
    <Card title={v.title} sub={v.subtitle}
      right={<div className="legend">
        {v.series.map((s, i) => <span key={s.key}><i style={{ background: INK[i] }} />{s.label}</span>)}
        {marks.length > 0 && <span><i style={{ background: MARK[marks[0].tone] ?? INK[0], width: 2, height: 10 }} />{marks[0].tone === "incident" ? "Labelled failure" : "Marker"}</span>}
      </div>}>
      <div style={{ height }}>
        <ResponsiveContainer>
          <ComposedChart data={data} margin={{ top: 6, right: right ? 4 : 12, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="#e4e8ec" vertical={false} />
            <XAxis dataKey="_t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={(x) => shortDate(x)}
              tick={{ fontSize: 11, fontFamily: "IBM Plex Mono", fill: "#5a6470" }} tickLine={false} axisLine={{ stroke: "#d5dae0" }} minTickGap={40} />
            <YAxis yAxisId="left" domain={v.series.some((x) => x.axis === "left" && x.style === "area") ? [0, "auto"] : ["auto", "auto"]} tickFormatter={(x) => fmt(x, leftFmt === "pct" ? "pct" : "number")} width={52}
              tick={{ fontSize: 11, fontFamily: "IBM Plex Mono", fill: "#5a6470" }} tickLine={false} axisLine={false} />
            {right && <YAxis yAxisId="right" orientation="right" tickFormatter={(x) => fmt(x, rightFmt === "pct" ? "pct" : "number")} width={48}
              tick={{ fontSize: 11, fontFamily: "IBM Plex Mono", fill: "#8a939d" }} tickLine={false} axisLine={false} />}
            {v.bands.map((b) => (
              <ReferenceArea key={b.label} yAxisId="left" x1={parseT(b.from)} x2={parseT(b.to)} fill="#14181d" fillOpacity={0.04}
                label={{ value: b.label, position: "insideTopLeft", fontSize: 10, fontFamily: "IBM Plex Mono", fill: "#8a939d" }} />
            ))}
            {v.thresholds.map((t, i) => (
              <ReferenceLine key={t.label} yAxisId={t.axis || "left"} y={t.value} stroke="#14181d" strokeDasharray="4 3" strokeOpacity={i ? 0.45 : 1}
                label={{ value: `${t.label} ${fmt(t.value, leftFmt)}`, position: i % 2 ? "insideBottomLeft" : "insideTopRight", fontSize: 10, fontFamily: "IBM Plex Mono", fill: "#39414a" }} />
            ))}
            {v.series.map((s, i) => {
              const common = { dataKey: s.key, yAxisId: s.axis, isAnimationActive: false, name: s.label } as const;
              if (s.style === "area") return <Area key={s.key} {...common} type="monotone" stroke={INK[i]} fill={INK[i]} fillOpacity={0.1} strokeWidth={1.2} dot={false} />;
              if (s.style === "bar") return <Bar key={s.key} {...common} fill={INK[i]} />;
              return <Line key={s.key} {...common} type={s.style === "step" ? "stepAfter" : "monotone"} stroke={INK[i]} strokeWidth={1.4} dot={false} />;
            })}
            <Tooltip content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as Record<string, any>;
              return (
                <div className="tip">
                  <div>{ts(p.t)}</div>
                  {v.series.map((s) => <div key={s.key}>{s.label}: <b>{fmt(p[s.key], fmts[s.key])}</b></div>)}
                </div>
              );
            }} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {marks.length > 0 && <Rug marks={marks} t0={data[0]._t} t1={data[data.length - 1]._t} left={52} right={right ? 52 : 12} />}
    </Card>
  );
}

/** Event ticks in a strip under the plot, aligned with its x-axis: readable even with hundreds of events. */
function Rug({ marks, t0, t1, left, right }: { marks: { _t: number; label: string; tone: string }[]; t0: number; t1: number; left: number; right: number }) {
  const span = Math.max(1, t1 - t0);
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 6, paddingLeft: 0 }}>
      <div style={{ position: "relative", height: 16, flex: 1, marginLeft: left, marginRight: right, background: "var(--wash)", borderRadius: 1 }}>
        {marks.filter((m) => m._t >= t0 && m._t <= t1).map((m, i) => (
          <span key={i} title={`${m.label} · ${new Date(m._t).toISOString().slice(0, 16).replace("T", " ")}`}
            style={{ position: "absolute", top: 2, bottom: 2, width: 2, left: `calc(${(100 * (m._t - t0)) / span}% - 1px)`,
              background: MARK[m.tone] ?? "#5a6470", opacity: 0.7 }} />
        ))}
      </div>
    </div>
  );
}

export function Bars({ v }: { v: BarsVisual }) {
  const max = v.format === "pct" ? 1 : v.format === "pct100" ? 100
    : Math.max(...v.rows.map((r) => Math.max(r.value ?? 0, r.baseline ?? 0)), 1e-9) * 1.08;
  const hasBase = v.rows.some((r) => r.baseline !== undefined && r.baseline !== null);
  return (
    <Card title={v.title} sub={v.subtitle}
      right={hasBase ? <div className="legend"><span><i style={{ background: "var(--fail)", width: 2, height: 10 }} />baseline</span></div> : undefined}>
      <div className="bars">
        {v.rows.map((r) => (
          <div className="row" key={r.label}>
            <span className="lab" title={r.label}>{r.label}{r.note && <small>{r.note}</small>}</span>
            <span className="bar">
              <span className={r.tone ?? ""} style={{ width: `${Math.min(100, (100 * (r.value ?? 0)) / max)}%` }} />
              {r.baseline !== undefined && r.baseline !== null && (
                <i style={{ left: `calc(${Math.min(100, (100 * r.baseline) / max)}% - 1px)` }} title={`baseline ${fmt(r.baseline, v.format)}`} />
              )}
            </span>
            <span className="val num">{fmt(r.value, v.format)}</span>
          </div>
        ))}
      </div>
    </Card>
  );
}
