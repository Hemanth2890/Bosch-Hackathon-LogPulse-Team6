import { Fragment, type ReactNode } from "react";
import { duration, fmt } from "../format";
import type { Explanation, Heatmap, Proof } from "../live";
import { Severity } from "./bits";

// The orchestrator's evidence bundle, drawn: incident, reason chain (one step per agent), explanation
// heatmaps, actions and the log lines behind them. Shared by the Live demo and Ask pages.

const AGENT_TONE: Record<string, string> = {
  "Log Analysis": "a1", Correlation: "a2", Prediction: "a3", Recommendation: "a4", "Check (labels)": "chk",
};

export function ProofLine({ p, what }: { p?: Proof; what: string }) {
  if (!p) return null;
  const f = (v: number) => (p.format === "pct" ? fmt(v, "pct") : fmt(v, "number"));
  return (
    <span className="proof" title={`${p.name}: held-out test period`}>
      {what}: <b>{f(p.value)}</b> vs {f(p.baseline)} {p.baseline_name}
      {p.lift ? <span className="lift">{p.lift.toFixed(1)}×</span> : null}
    </span>
  );
}

function shade(v: number, max: number, tone: string) {
  const a = max > 0 ? Math.min(1, Math.max(0, v / max)) : 0;
  return tone === "accent" ? `rgba(255,106,0,${0.06 + 0.84 * a})` : `rgba(20,24,29,${0.04 + 0.82 * a})`;
}

export function HeatmapView({ h }: { h: Heatmap }) {
  const max = Math.max(0, ...h.values.flat());
  const tone = h.id === "messages" ? "accent" : "ink";
  const many = h.cols.length > 14;
  return (
    <div className="card heat">
      <div className="card-title"><div><h3>{h.title}</h3><p>{h.subtitle}</p></div></div>
      <div className="heat-grid" style={{ gridTemplateColumns: `minmax(90px, ${h.id === "messages" ? "38%" : "30%"}) repeat(${h.cols.length}, minmax(${many ? 12 : 34}px, 1fr))${h.row_totals ? " 44px" : ""}` }}>
        <span />
        {h.cols.map((c, j) => (
          <span key={j} className={`heat-col${h.mark && j >= h.mark[0] && j <= h.mark[1] ? " in" : ""}`}>{many ? (j % 3 === 0 ? c : "") : c}</span>
        ))}
        {h.row_totals && <span className="heat-col">score</span>}
        {h.rows.map((r, i) => (
          <Fragment key={i}>
            <span className="heat-row" title={r}>{h.row_tags?.[i] && <i className={`lvl lvl-${h.row_tags[i]}`}>{h.row_tags[i]}</i>}{r}</span>
            {h.values[i].map((v, j) => (
              <span key={j} className={`heat-cell${h.mark && j >= h.mark[0] && j <= h.mark[1] ? " in" : ""}`}
                style={{ background: shade(v, max, tone), color: v / (max || 1) > 0.55 ? "#fff" : "var(--ink-2)" }}
                title={`${r} · ${h.cols[j]}: ${h.counts ? `${h.counts[i][j]} lines` : h.raw ? `factor ${h.raw[i][j]} → +${v}` : v}`}>
                {!many && v ? (Math.abs(v) < 1 ? v.toFixed(2) : v.toFixed(1)) : ""}
              </span>
            ))}
            {h.row_totals && <span className="heat-total">{h.row_totals[i].toFixed(2)}</span>}
          </Fragment>
        ))}
      </div>
    </div>
  );
}

export function ReasonChain({ e }: { e: Explanation }) {
  return (
    <ol className="chain">
      {e.reason_chain.map((c, i) => (
        <li key={i} className={AGENT_TONE[c.agent] ?? ""}>
          <span className="chain-agent">{c.agent}</span>
          <p>{c.text}</p>
          {c.ids.length > 0 && <span className="chain-ids">{c.ids.map((x) => <code key={x} className="mono">{x}</code>)}</span>}
        </li>
      ))}
    </ol>
  );
}

export function IncidentCard({ e, proof, children }: { e: Explanation; proof?: Record<string, Proof>; children?: ReactNode }) {
  const i = e.incident;
  return (
    <div className="card incident">
      <div className="incident-top">
        <div>
          <span className="eyebrow">Incident <span className="mono">{i.id}</span> · {i.start.slice(0, 16)}</span>
          <h2>Most likely root cause: {i.root_cause}</h2>
          <p className="where mono">{i.where}</p>
        </div>
        <div className="incident-badges">
          <Severity v={i.severity} />
          <span className={`pill plain conf-${i.confidence}`}>{i.confidence} confidence</span>
          {e.labelled_failure ? <span className="pill v-pass">Real failure (label {e.labelled_failure.type})</span>
            : <span className="pill v-info">No labelled failure</span>}
        </div>
      </div>
      {proof?.correlation && <p className="small muted" style={{ marginTop: 8 }}><ProofLine p={proof.correlation} what="High-confidence root causes real" /> (held-out test)</p>}
      {children}
    </div>
  );
}

export function Actions({ e }: { e: Explanation }) {
  if (!e.actions.length) return <p className="muted small">No actions for this incident.</p>;
  return (
    <div className="actions">
      {e.actions.map((a) => (
        <div key={a.id} className="action">
          <span className={`prio prio-${a.priority}`}>{a.priority}</span>
          <div>
            <p>{a.action}</p>
            <span className="small muted">
              <span className="mono">{a.id}</span> · {a.action_type} · confidence {fmt(a.confidence, "pct")}
              {a.recovery_s ? ` · recovery ~${duration(a.recovery_s)}` : ""}
              {a.approval_required && <b className="approve"> · needs human approval</b>}
            </span>
            {a.wrong_if && <span className="small faint">Wrong if: {a.wrong_if}</span>}
          </div>
        </div>
      ))}
    </div>
  );
}

export function LogLines({ lines }: { lines: Explanation["evidence_lines"] }) {
  if (!lines.length) return null;
  return (
    <div className="loglines">
      {lines.map((l) => (
        <div key={l.event_id} className={`logline lv-${l.level}`}>
          <span className="mono t">{String(l.ts).slice(5, 19).replace("T", " ")}</span>
          <span className={`lvl lvl-${l.level}`}>{l.level}</span>
          <span className="mono svc">{l.service}</span>
          <span className="msg">{l.message}</span>
          <span className="mono id">{l.event_id}</span>
        </div>
      ))}
    </div>
  );
}

export function EvidenceView({ e, proof }: { e: Explanation; proof?: Record<string, Proof> }) {
  return (
    <div className="evidence">
      <IncidentCard e={e} proof={proof} />
      <div className="grid ev-split">
        <div className="card"><div className="card-title"><div><h3>Why: the agents' findings, in order</h3>
          <p>The orchestrator links each agent's output by id. No step is written by the LLM.</p></div></div>
          <ReasonChain e={e} /></div>
        <div className="card"><div className="card-title"><div><h3>What to do</h3><p>Recommendation agent, most urgent first</p></div></div>
          <Actions e={e} /></div>
      </div>
      <div className="section-head"><h2>Explanation heatmaps</h2><p>Built from the agents' own attributions: hover a cell for its value</p></div>
      <div className="grid heats">{e.heatmaps.map((h) => <HeatmapView key={h.id} h={h} />)}</div>
      <div className="card"><div className="card-title"><div><h3>Evidence: the log lines</h3><p>Original lines the root cause cites, by event_id</p></div></div>
        <LogLines lines={e.evidence_lines} /></div>
    </div>
  );
}

export function Markdown({ text }: { text: string }) {
  const inline = (s: string, k: string): ReactNode[] =>
    s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((p, i) =>
      p.startsWith("**") && p.endsWith("**") && p.length > 4 ? <b key={`${k}${i}`}>{p.slice(2, -2)}</b>
        : p.startsWith("`") && p.endsWith("`") && p.length > 2 ? <code key={`${k}${i}`} className="mono">{p.slice(1, -1)}</code> : p);
  const out: ReactNode[] = [];
  const lines = text.replace(/\r/g, "").split("\n");
  for (let i = 0; i < lines.length;) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (/^\s*([-*•]|\d+\.)\s/.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*•]|\d+\.)\s/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*•]|\d+\.)\s/, ""));
      out.push(<ul key={i}>{items.map((t, j) => <li key={j}>{inline(t, `l${i}${j}`)}</li>)}</ul>);
    } else {
      const buf: string[] = [];
      while (i < lines.length && lines[i].trim() && !/^\s*([-*•]|\d+\.)\s/.test(lines[i])) buf.push(lines[i++].replace(/^#+\s|^>\s?/, ""));
      out.push(<p key={i}>{inline(buf.join(" "), `p${i}`)}</p>);
    }
  }
  return <div className="md">{out}</div>;
}
