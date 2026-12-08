import { Link, useOutletContext, useParams } from "react-router-dom";
import { useReports } from "../api";
import { Card, Empty, Loading, StatusPill, VerdictBar, VerdictCounts, VerdictPill } from "../components/bits";
import { scaleMax } from "../components/TestCard";
import { fmt, liftText } from "../format";
import type { AgentReport, Index, Test } from "../types";

const COLOR: Record<string, string> = { pass: "#1e7b4f", weak: "#d49a2a", fail: "#b42318", info: "#5a6470", missing: "#aab2bb" };

/** Dumbbell: baseline (hollow) to agent (filled), on the test's own scale. */
function Dumbbell({ t }: { t: Test }) {
  const max = scaleMax(t.format, t.value, t.baseline);
  const x = (v: number) => 4 + 92 * Math.min(1, Math.max(0, v / max));
  const c = COLOR[t.verdict];
  return (
    <svg viewBox="0 0 100 26" preserveAspectRatio="none" aria-hidden="true">
      <line x1="4" x2="96" y1="13" y2="13" stroke="#e4e8ec" strokeWidth="6" vectorEffect="non-scaling-stroke" />
      {t.value !== null && t.baseline !== null && (
        <line x1={x(t.baseline)} x2={x(t.value)} y1="13" y2="13" stroke={c} strokeWidth="3" vectorEffect="non-scaling-stroke" />
      )}
      {t.baseline !== null && <line x1={x(t.baseline)} x2={x(t.baseline)} y1="5" y2="21" stroke="#5a6470" strokeWidth="2" vectorEffect="non-scaling-stroke" />}
      {t.value !== null && <line x1={x(t.value)} x2={x(t.value)} y1="3" y2="23" stroke={c} strokeWidth="5" vectorEffect="non-scaling-stroke" />}
    </svg>
  );
}

export function Validation() {
  const { ds = "" } = useParams();
  const index = useOutletContext<Index>();
  const agents = index.agents;
  const reps = useReports(ds, agents.map((a) => a.id));
  if (reps.loading) return <div className="page"><Loading h={90} /><Loading h={320} /></div>;
  const list = (reps.data ?? []).filter((r): r is AgentReport => !!r);
  const built = list.filter((r) => r.status !== "planned");
  if (!built.length) return <Empty title="No agent reports published for this dataset" />;

  const all = built.flatMap((r) => r.tests);
  const judged = all.filter((t) => ["pass", "weak", "fail"].includes(t.verdict));
  const total = { pass: 0, weak: 0, fail: 0, info: 0, missing: 0 } as Record<string, number>;
  all.forEach((t) => total[t.verdict]++);
  const unit = built.reduce((s, r) => ({ p: s.p + (r.unit_tests?.passed ?? 0), n: s.n + (r.unit_tests ? r.unit_tests.passed + r.unit_tests.failed + r.unit_tests.skipped : 0), f: s.f + (r.unit_tests?.failed ?? 0) }), { p: 0, n: 0, f: 0 });
  const checks = built.flatMap((r) => r.checks);
  const dsMeta = index.datasets.find((d) => d.id === ds)!;

  return (
    <div className="page">
      <div className="head">
        <div>
          <span className="eyebrow">{dsMeta.name} · every agent, held-out data</span>
          <h1 style={{ marginTop: 6 }}>Test results</h1>
          <p className="lede">Each result compares an agent with a simple baseline on data it never trained on. Green clearly beats it
            (≥ 1.25× or +10 points), amber only just beats it, red does not. Grey results have no fair baseline and are reported, not judged.</p>
        </div>
      </div>

      <div className="kpis">
        <div className="kpi"><span className="eyebrow">Beat their baseline</span><span className="v num" style={{ color: "var(--pass)" }}>{total.pass}<span className="muted" style={{ fontSize: "1rem" }}> / {judged.length}</span></span><span className="h">judged results</span></div>
        <div className="kpi"><span className="eyebrow">Only just</span><span className="v num" style={{ color: "var(--weak)" }}>{total.weak}</span><span className="h">beats, but not by much</span></div>
        <div className="kpi"><span className="eyebrow">Do not beat it</span><span className="v num" style={{ color: "var(--fail)" }}>{total.fail}</span><span className="h">honest misses</span></div>
        <div className="kpi"><span className="eyebrow">Unit tests</span><span className="v num" style={{ color: unit.f ? "var(--fail)" : undefined }}>{unit.n ? `${unit.p}/${unit.n}` : "—"}</span><span className="h">{unit.n ? "passed" : "publish with --tests"}</span></div>
        <div className="kpi"><span className="eyebrow">Integrity checks</span><span className="v num">{checks.filter((c) => c.status === "pass").length}/{checks.length}</span><span className="h">{checks.filter((c) => c.status === "warn").length} warnings, {checks.filter((c) => c.status === "fail").length} failed</span></div>
      </div>

      <section className="section">
        <div className="section-head"><h2>Scoreboard</h2><p>Click an agent for its full page</p></div>
        <div className="matrix">
          <div className="mrow h"><span className="eyebrow">Agent</span><span className="eyebrow">Held-out results</span><span className="eyebrow">Unit tests</span><span className="eyebrow">Checks</span></div>
          {list.map((r) => (
            <div className="mrow" key={r.id}>
              <span className="name">
                {r.status === "planned" ? <b className="muted">{r.short}</b> : <Link to={`/${ds}/agents/${r.id}`} className="link" style={{ alignSelf: "flex-start" }}><b>{r.short}</b></Link>}
                <StatusPill s={r.status} />
              </span>
              {r.tests.length ? (
                <span style={{ display: "flex", flexDirection: "column", gap: 6 }}><VerdictBar counts={r.summary} /><VerdictCounts counts={r.summary} /></span>
              ) : <span className="muted small">{r.status === "planned" ? "not built yet" : "no held-out tests reported"}</span>}
              <span className="mono small">{r.unit_tests ? `${r.unit_tests.passed}/${r.unit_tests.passed + r.unit_tests.failed + r.unit_tests.skipped} passed` : "—"}</span>
              <span className="mono small">{r.checks.length ? `${r.checks.filter((c) => c.status === "pass").length}/${r.checks.length} pass` : "—"}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="section-head"><h2>Every result against its baseline</h2>
          <div className="legend">
            <span><i style={{ background: "#5a6470", width: 2, height: 12 }} />baseline</span>
            <span><i style={{ background: "#1e7b4f", width: 4, height: 12 }} />agent (colour = verdict)</span>
          </div>
        </div>
        <div className="matrix">
          {built.filter((r) => r.tests.length).map((r) => (
            <div key={r.id}>
              <div className="group-head">
                <Link to={`/${ds}/agents/${r.id}`} className="link"><b>{r.name}</b></Link>
                <VerdictCounts counts={r.summary} />
              </div>
              {r.tests.map((t) => (
                <div className="dumb" key={t.id}>
                  <span className="lab">{t.name}<small>{t.baseline_name ? `vs ${t.baseline_name}` : t.verdict === "missing" ? "not scorable here" : "no baseline"}</small></span>
                  <Dumbbell t={t} />
                  <span className="nums num">{fmt(t.value, t.format)}{t.baseline !== null && <span className="muted"> / {fmt(t.baseline, t.format)}</span>}<br /><span className="muted">{liftText(t.lift, t.verdict, t.higher_is_better)}</span></span>
                  <span style={{ textAlign: "right" }}><VerdictPill v={t.verdict} /></span>
                </div>
              ))}
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="section-head"><h2>Both datasets</h2><p>Held-out results per agent and dataset</p></div>
        <div className="grid g2">
          {index.datasets.map((d) => (
            <Card key={d.id} title={d.name} sub={d.labels} tight>
              <div className="list">
                {index.agents.filter((a) => d.agents[a.id] && d.agents[a.id].status !== "planned").map((a) => {
                  const s = d.agents[a.id];
                  return (
                    <div key={a.id} style={{ gridTemplateColumns: "130px 1fr" }}>
                      <span className="small" style={{ fontWeight: 500 }}>{a.short}</span>
                      <span style={{ display: "flex", flexDirection: "column", gap: 4 }}><VerdictBar counts={s} /><VerdictCounts counts={s} /></span>
                    </div>
                  );
                })}
              </div>
            </Card>
          ))}
        </div>
      </section>
    </div>
  );
}
