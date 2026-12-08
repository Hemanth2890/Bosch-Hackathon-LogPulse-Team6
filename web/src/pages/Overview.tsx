import { Link, useOutletContext, useParams } from "react-router-dom";
import { api, useData, useReports } from "../api";
import { Card, Empty, Kpis, Loading, PlaybookCounts, Severity, StatusPill, VerdictBar, VerdictCounts } from "../components/bits";
import { Timeseries } from "../components/Visuals";
import { duration, fmt, ts } from "../format";
import type { AgentReport, Index, Row, TimeseriesVisual } from "../types";

function Pipeline({ ds, reps }: { ds: string; reps: AgentReport[] }) {
  return (
    <div className="pipeline" role="list" aria-label="Agent pipeline">
      {reps.map((r) => {
        const inner = (
          <>
            <div className="step">
              <span className="eyebrow">{String(r.order).padStart(2, "0")}</span>
              <StatusPill s={r.status} />
            </div>
            <h3>{r.short}</h3>
            <p className="role">{r.role}</p>
            {r.tests.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <VerdictBar counts={r.summary} /><VerdictCounts counts={r.summary} />
              </div>
            )}
            {r.playbook && r.playbook.checks.length > 0 && <span className="pb-head"><span className="mono small muted">playbook</span><PlaybookCounts s={r.playbook.summary} /></span>}
            {r.unit_tests && <span className="mono small muted">unit tests {r.unit_tests.passed}/{r.unit_tests.passed + r.unit_tests.failed + r.unit_tests.skipped}</span>}
          </>
        );
        return r.status === "planned"
          ? <div className="stage planned" role="listitem" key={r.id}>{inner}</div>
          : <Link to={`/${ds}/agents/${r.id}`} className="stage" role="listitem" key={r.id}>{inner}</Link>;
      })}
    </div>
  );
}

function TopActions({ ds, rep }: { ds: string; rep: AgentReport | undefined }) {
  const f = rep?.findings;
  const rows = useData(() => (f ? api.findings(ds, f.file) : null), [ds, f?.file]);
  if (!f) return null;
  if (rows.loading) return <Loading h={220} />;
  const seen = new Set<string>();
  const top = (rows.data ?? []).filter((r: Row) => r.priority === "High" && !seen.has(r.category) && !!seen.add(r.category)).slice(0, 5);
  return (
    <Card title="Highest-priority actions" sub="From the Recommendation agent: the most urgent action for each kind of fault"
      right={<Link className="link small" to={`/${ds}/agents/recommendation`}>All {f.count.toLocaleString()} →</Link>}>
      {top.length === 0 ? <p className="muted small">No High-priority actions.</p> : (
        <div className="list">
          {top.map((r) => (
            <div key={r.id} style={{ gridTemplateColumns: "84px 1fr" }}>
              <Severity v={r.priority} />
              <span>
                <span style={{ display: "block" }}>{r.action}</span>
                <span className="d mono">{r.category} · confidence {fmt(r.confidence, "pct")} · recovery ~{duration(r.recovery_s)} · {r.approval}</span>
              </span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function TopIncidents({ ds, rep }: { ds: string; rep: AgentReport | undefined }) {
  const f = rep?.findings;
  const rows = useData(() => (f ? api.findings(ds, f.file) : null), [ds, f?.file]);
  if (!f) return null;
  if (rows.loading) return <Loading h={220} />;
  const top = (rows.data ?? []).filter((r: Row) => r.confidence === "High" || r.severity === "High").slice(0, 5);
  return (
    <Card title="Most confident root causes" sub="From the Correlation agent"
      right={<Link className="link small" to={`/${ds}/agents/correlation`}>All {f.count.toLocaleString()} →</Link>}>
      <div className="list">
        {top.map((r) => (
          <div key={r.id} style={{ gridTemplateColumns: "84px 1fr" }}>
            <Severity v={r.severity} />
            <span>
              <span style={{ display: "block" }}><b className="mono">{r.cause}</b> · {r.where}</span>
              <span className="d mono">{r.id} · {ts(r.start)} · {r.anomalies} anomal{r.anomalies === 1 ? "y" : "ies"} · {r.confidence} confidence</span>
            </span>
          </div>
        ))}
      </div>
    </Card>
  );
}

export function Overview() {
  const { ds = "" } = useParams();
  const index = useOutletContext<Index>();
  const ov = useData(() => api.overview(ds), [ds]);
  const reps = useReports(ds, index.agents.map((a) => a.id));
  if (ov.loading || reps.loading) return <div className="page"><Loading h={110} /><Loading h={180} /><Loading h={280} /></div>;
  if (ov.error || !ov.data) return <Empty title="No overview published">{ov.error}</Empty>;
  const o = ov.data;
  const list = (reps.data ?? []).filter((r): r is AgentReport => !!r);
  const by = Object.fromEntries(list.map((r) => [r.id, r]));
  const allTests = list.flatMap((r) => r.tests);
  const pass = allTests.filter((t) => t.verdict === "pass").length;
  const judged = allTests.filter((t) => ["pass", "weak", "fail"].includes(t.verdict)).length;
  const levels = o.levels ?? {};
  const errs = (levels.ERROR ?? 0) + (levels.FATAL ?? 0) + (levels.SEVERE ?? 0) + (levels.FAILURE ?? 0);

  const activity: TimeseriesVisual | null = o.activity ? {
    kind: "timeseries", id: "activity", title: "Activity and labelled failures",
    subtitle: `Log lines and error lines per ${o.activity.freq}; the strip below marks labelled failures (ground truth)`,
    points: o.activity.points as any, markers: o.incidents.slice(0, 700).map((i) => ({ t: i.start, label: i.id, tone: "incident" })),
    series: [{ key: "events", label: "Log lines", style: "area", axis: "left", format: "int" },
             { key: "errors", label: "Error lines", style: "line", axis: "right", format: "int" }],
    thresholds: [], bands: [],
  } : null;

  return (
    <div className="page">
      <div className="head">
        <div>
          <span className="eyebrow">{o.domain}</span>
          <h1 style={{ marginTop: 6 }}>{o.name}</h1>
          <p className="lede">{o.labels}</p>
        </div>
        <div className="head-meta">
          <div><span className="eyebrow">From</span><strong>{ts(o.start)}</strong></div>
          <div><span className="eyebrow">To</span><strong>{ts(o.end)}</strong></div>
          <div><span className="eyebrow">Window</span><strong>{o.window ?? "—"}</strong></div>
        </div>
      </div>

      <Kpis items={[
        { label: "Log lines", value: o.events, format: "int" },
        { label: "Error / fatal lines", value: errs, format: "int" },
        { label: "Message types", value: o.templates, format: "int" },
        { label: "Labelled failures", value: o.incidents.length, format: "int", hint: "ground truth, for scoring only" },
        { label: "Results beating baseline", value: judged ? `${pass} / ${judged}` : "—", format: "text", hint: "held-out, all agents" },
      ]} />

      <section className="section">
        <div className="section-head">
          <div><span className="eyebrow">Multi-agent workflow</span><h2 style={{ marginTop: 4 }}>Pipeline</h2></div>
          <Link to={`/${ds}/validation`} className="btn primary">See all test results →</Link>
        </div>
        <Pipeline ds={ds} reps={list} />
      </section>

      {activity && <Timeseries v={activity} height={240} />}

      <div className="grid g2">
        <TopIncidents ds={ds} rep={by.correlation} />
        <TopActions ds={ds} rep={by.recommendation} />
      </div>
    </div>
  );
}
