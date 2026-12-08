import { useParams } from "react-router-dom";
import { api, useData } from "../api";
import { Card, Checks, Empty, Kpis, Loading, Notes, PlaybookCounts, StatusPill, Units, VerdictBar, VerdictCounts } from "../components/bits";
import { FindingsTable } from "../components/Findings";
import { TestCard } from "../components/TestCard";
import { VisualCard } from "../components/Visuals";
import { ts } from "../format";

export function AgentPage() {
  const { ds = "", agent = "" } = useParams();
  const r = useData(() => api.report(ds, agent), [ds, agent]);
  if (r.loading) return <div className="page"><Loading h={90} /><Loading h={240} /></div>;
  if (r.error || !r.data) return <Empty title="No report for this agent">{r.error}</Empty>;
  const a = r.data;
  const judged = a.tests.filter((t) => t.verdict === "pass" || t.verdict === "weak" || t.verdict === "fail");
  const ts_ = a.visuals.filter((v) => v.kind === "timeseries");
  const others = a.visuals.filter((v) => v.kind !== "timeseries");

  return (
    <div className="page">
      <div className="head">
        <div>
          <span className="eyebrow">Agent {String(a.order).padStart(2, "0")} · {a.short}</span>
          <h1 style={{ marginTop: 6 }}>{a.name}</h1>
          <p className="lede">{a.role}</p>
        </div>
        <div className="head-meta">
          <div><span className="eyebrow">Status</span><StatusPill s={a.status} /></div>
          <div><span className="eyebrow">Outputs from</span><strong>{ts(a.ran_at)}</strong></div>
          {a.seconds !== null && <div><span className="eyebrow">Run time</span><strong>{a.seconds} s</strong></div>}
        </div>
      </div>

      {a.status === "error" && <Empty title="The adapter failed on this agent's outputs">{a.error}</Empty>}
      {a.status === "not_run" && <Empty title="This agent has no outputs for this dataset yet">{a.notes.join(" ")}</Empty>}
      {a.status === "ok" && <>
        <Kpis items={a.kpis} />

        <section className="section" aria-labelledby="tested">
          <div className="section-head">
            <div>
              <span className="eyebrow">Held-out evaluation</span>
              <h2 id="tested" style={{ marginTop: 4 }}>Tested results</h2>
            </div>
            <div style={{ minWidth: 260, display: "flex", flexDirection: "column", gap: 6 }}>
              <VerdictBar counts={a.summary} />
              <VerdictCounts counts={a.summary} />
            </div>
          </div>
          <p className="muted small" style={{ marginTop: -8 }}>
            {judged.length
              ? `${a.summary.pass} of ${judged.length} judged results clearly beat their baseline. Each card compares the agent with a simple rule on data it never trained on.`
              : "Nothing here could be judged against a baseline on this dataset."}
          </p>
          <div className="tests">{a.tests.map((t) => <TestCard key={t.id} t={t} />)}</div>
        </section>

        {a.playbook && (
          <section className="section" aria-labelledby="playbook">
            <div className="section-head">
              <div>
                <span className="eyebrow">Playbook · <span className="mono">{a.playbook.file}</span></span>
                <h2 id="playbook" style={{ marginTop: 4 }}>Definition of done</h2>
              </div>
              <PlaybookCounts s={a.playbook.summary} />
            </div>
            <p className="muted small" style={{ marginTop: -8 }}>
              The agent checks its own output against its playbook after every run and writes the result into{" "}
              <code className="mono">{a.playbook.source}</code>. Unverified means the data cannot decide it (for example, no failures to score).
            </p>
            <Card><Checks items={a.playbook.checks} /></Card>
          </section>
        )}

        <div className="grid g2">
          <Card title="Integrity checks" sub="Evidence, splits and schema rules the project requires">
            <Checks items={a.checks} />
          </Card>
          <Card title="Unit tests" sub={a.unit_tests ? a.unit_tests.files.join(", ") : "pytest"}>
            <Units u={a.unit_tests} />
          </Card>
        </div>

        <Notes items={a.notes} />

        {ts_.map((v) => <VisualCard key={v.id} v={v} />)}
        {others.length > 0 && <div className="grid g-auto">{others.map((v) => <VisualCard key={v.id} v={v} />)}</div>}

        {a.findings && (
          <section className="section" aria-labelledby="findings">
            <div className="section-head">
              <div>
                <span className="eyebrow">What the agent produced</span>
                <h2 id="findings" style={{ marginTop: 4 }}>{a.findings.title}</h2>
              </div>
              <p>{a.findings.count.toLocaleString()} rows · every row cites log lines</p>
            </div>
            <FindingsTable ds={ds} f={a.findings} />
          </section>
        )}
      </>}
    </div>
  );
}
