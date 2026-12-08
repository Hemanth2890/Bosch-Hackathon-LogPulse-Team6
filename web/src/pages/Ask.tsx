import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { apiDown, live, type AskResult } from "../live";
import { AnswerView } from "./Live";

// The Advisor over the full run: plain-language question in, evidence-backed answer out.

const EXAMPLES: Record<string, string[]> = {
  bgl: ["Why did the compute card crash on 5 December?", "What happened on rack R63 on 28 November and what should we do?",
        "Summarise the incidents in the first week of December", "How good is the prediction agent?", "What is Isolation Forest?"],
  openstack: ["Why were VMs slow on 14 May?", "Explain incident OPENSTACK-C0002", "How reliable are the root causes?",
              "What does PR-AUC mean?"],
};

export function Ask() {
  const { ds = "" } = useParams();
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [hist, setHist] = useState<AskResult[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [llm, setLlm] = useState<boolean | null>(null);
  useEffect(() => { setHist([]); live.health().then((h) => setLlm(h.llm)).catch(() => setLlm(null)); }, [ds]);

  async function ask(text: string) {
    if (!text.trim() || busy) return;
    setBusy(true); setErr(null); setQ(text);
    try { const r = await live.ask(text, ds); setHist((h) => [r, ...h]); setQ(""); }
    catch (e: any) { setErr(apiDown(String(e.message)) ? "The LogPulse API is not running: docker compose up --build -d" : String(e.message)); }
    finally { setBusy(false); }
  }

  return (
    <div className="page ask">
      <section className="head"><div>
        <span className="eyebrow">Agent 5 · Advisor</span>
        <h1>Ask about the logs</h1>
        <p className="lede">The LLM only turns your question into a query and words the answer. The orchestrator collects what every agent
          found, with the log lines and explanation heatmaps. Ids the answer cites are checked against that evidence.</p>
        {llm === false && <p className="small muted" style={{ marginTop: 8 }}>No LLM key is set: questions are read by rules and answers come from a template, from the same evidence.</p>}
      </div></section>
      <form className="ask-row big" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Ask about ${ds.toUpperCase()}…`} maxLength={1000} aria-label="Question" autoFocus />
        <button className="btn primary" disabled={busy || !q.trim()}>{busy ? "Asking…" : "Ask"}</button>
      </form>
      <div className="ask-examples">{(EXAMPLES[ds] ?? []).map((x) => <button key={x} className="chip" onClick={() => ask(x)} disabled={busy}>{x}</button>)}</div>
      {err && <p className="err">{err}</p>}
      {hist.map((r, i) => (
        <section key={hist.length - i} className="qa">
          <h2 className="q">{r.question}</h2>
          <div className="card"><AnswerView r={r} full /></div>
        </section>
      ))}
    </div>
  );
}
