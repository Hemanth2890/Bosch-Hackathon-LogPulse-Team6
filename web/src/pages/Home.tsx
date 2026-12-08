import { Link, useParams } from "react-router-dom";
import { api, useData, useReports } from "../api";
import { Loading } from "../components/bits";
import { fmt } from "../format";
import type { AgentReport, Test as TestResult } from "../types";

// "How it works": one card per agent (what it does, how it is measured, the headline result vs its
// baseline), then the way into the live demo. Detail lives in the Full report pages.

interface AgentCard { id: string; n: string; name: string; does: string; how: string; measured: string; tests: string[] }

const CARDS: AgentCard[] = [
  { id: "orchestrator", n: "0", name: "Orchestrator", tests: [],
    does: "Runs the four agents in order (LangGraph), checks every hand-off, retries only transient errors and keeps an audit trail.",
    how: "For a question it collects each agent's findings for that incident and combines them into one evidence bundle.",
    measured: "Its own definition of done: agents in dependency order, fresh outputs that pass the schema, every cited id exists upstream." },
  { id: "log_analysis", n: "1", name: "Log Analysis", tests: ["Flagged windows that are real", "Failures detected"],
    does: "Cuts logs into 5-minute windows and finds what is abnormal: error spikes, unusual mixes of messages, never-seen messages, slow requests.",
    how: "Four unsupervised detectors (z-score, Isolation Forest, novelty, duration) and a false-alarm gate. No labels needed.",
    measured: "Share of flagged windows that hold a real failure, vs a random window." },
  { id: "correlation", n: "2", name: "Correlation", tests: ["High confidence means real", "Root-cause rack misses"],
    does: "Groups related anomalies into incidents and ranks the likely root cause: service, rack, host.",
    how: "Six factors: past culprit, errors vs its own 24 h, abnormal first, dependencies, worst level, share of abnormal lines.",
    measured: "How often High-confidence incidents are real, and how often the named rack is wrong vs a random affected one." },
  { id: "prediction", n: "3", name: "Prediction", tests: ["Beats chance (PR-AUC)", "Beats 'this part often fails'"],
    does: "Every 5 minutes, scores each part's risk of a failure in the next 30 minutes: Low, Medium or High.",
    how: "A model trained on the past only; scored on a later period it never saw.",
    measured: "PR-AUC on the unseen period vs chance and vs the rule \"flag the parts that failed most before\"." },
  { id: "recommendation", n: "4", name: "Recommendation", tests: ["High priority is real", "Diagnoses the right fault"],
    does: "Proposes ranked actions (diagnose, mitigate, fix) with priority, confidence, recovery time and whether a human must approve.",
    how: "Playbook rules matched to the evidence lines; each rule's trust learned from earlier anomalies.",
    measured: "How often High-priority actions address a real failure, and whether the diagnosed fault is right." },
  { id: "advisor", n: "5", name: "Advisor", tests: [],
    does: "Answers plain-language questions: why did this fail, what should we do, what does this number mean.",
    how: "The LLM only reads the question and words the answer. The orchestrator collects the evidence; every id is checked.",
    measured: "Answers may only cite ids present in the evidence; otherwise a template answer from the same evidence is shown." },
];

function Result({ t }: { t: TestResult }) {
  const f = (v: number | null) => fmt(v, t.format === "pct" ? "pct" : t.format);
  const lower = t.higher_is_better === false;
  return (
    <div className="res">
      <span className={`pill plain v-${t.verdict}`}>{t.verdict === "pass" ? "beats baseline" : t.verdict}</span>
      <span className="res-name">{t.name}</span>
      <span className="res-val"><b>{f(t.value)}</b> vs {f(t.baseline)} <span className="muted">{t.baseline_name}</span>
        {t.lift ? <span className="lift">{t.lift.toFixed(1)}×{lower ? " fewer" : ""}</span> : null}</span>
    </div>
  );
}

export function Home() {
  const { ds = "" } = useParams();
  const reps = useReports(ds, CARDS.filter((c) => c.tests.length).map((c) => c.id));
  const ov = useData(() => api.overview(ds), [ds]);
  const by: Record<string, AgentReport> = Object.fromEntries((reps.data ?? []).filter(Boolean).map((r) => [r!.id, r!]));
  const judged = Object.values(by).flatMap((r) => r.tests).filter((t) => ["pass", "weak", "fail"].includes(t.verdict));
  const o = ov.data;

  return (
    <div className="page home">
      <section className="hero">
        <div>
          <span className="eyebrow">LogPulse · multi-agent log analysis</span>
          <h1>From raw logs to the cause, the risk and the fix, with evidence.</h1>
          <p className="lede">Four agents each answer one question: <b>what is wrong</b>, <b>why</b>, <b>will it happen again</b>,
            <b> what should we do</b>. An orchestrator runs them and links their findings; an advisor answers questions in plain words.
            Every claim cites the original log lines.</p>
          <div className="hero-cta">
            <Link className="btn primary" to={`/${ds}/live`}>Run the live demo →</Link>
            <Link className="btn" to={`/${ds}/ask`}>Ask the advisor</Link>
          </div>
        </div>
        <div className="hero-facts">
          <div><span className="eyebrow">Log lines</span><b>{o ? fmt(o.events, "int") : "—"}</b><span>{o?.domain}</span></div>
          <div><span className="eyebrow">Labelled failures</span><b>{o ? fmt(o.incidents.length, "int") : "—"}</b><span>used only to grade the agents</span></div>
          <div><span className="eyebrow">Results beating baseline</span><b>{judged.length ? `${judged.filter((t) => t.verdict === "pass").length} / ${judged.length}` : "—"}</b><span>held-out, all agents</span></div>
        </div>
      </section>

      <section className="section">
        <div className="section-head"><h2>The agents</h2><p>What each does, how it works, and how we know it works</p></div>
        {reps.loading ? <Loading h={300} /> : (
          <div className="agents">
            {CARDS.map((c) => {
              const r = by[c.id];
              const tests = c.tests.map((n) => r?.tests.find((t) => t.name === n)).filter(Boolean) as TestResult[];
              return (
                <article key={c.id} className={`agent-card ag-${c.id}`}>
                  <header><span className="ag-n">{c.n}</span><h3>{c.name}</h3></header>
                  <p className="does">{c.does}</p>
                  <dl>
                    <dt>How</dt><dd>{c.how}</dd>
                    <dt>Measured</dt><dd>{c.measured}</dd>
                  </dl>
                  {tests.length > 0 && <div className="results">{tests.map((t) => <Result key={t.id} t={t} />)}</div>}
                  {r && <Link className="more" to={`/${ds}/agents/${c.id}`}>Full results →</Link>}
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="section">
        <div className="section-head"><h2>How we test</h2></div>
        <div className="rules">
          <div><b>Past only.</b> Data is split by time: models learn on earlier logs and are scored on a later period they never saw.</div>
          <div><b>Always vs a baseline.</b> Every number is compared with chance or a simple rule. It counts only at 1.25× better or more.</div>
          <div><b>Labels grade, never decide.</b> The dataset's failure labels are the answer key for scoring; no agent reads them to detect anything.</div>
          <div><b>Evidence for every claim.</b> Each anomaly, root cause and action cites event_ids of real log lines, and the ids are checked.</div>
        </div>
      </section>
    </div>
  );
}
