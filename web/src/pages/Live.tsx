import { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { Area, Bar, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Empty, Loading } from "../components/bits";
import { EvidenceView, Markdown } from "../components/Evidence";
import { duration, fmt, parseT } from "../format";
import { apiDown, live, type AskResult, type Bundle, type Preset, type ReplayStatus, type Step, type WindowView } from "../live";

// Live demo (option B): replay a slice of the real logs and run the real agents on it, through the orchestrator.

const STEP_ROLE: Record<string, string> = {
  replay: "plays the window's log lines back", log_analysis: "what is wrong?", correlation: "why did it happen?",
  prediction: "will it break soon?", recommendation: "what should we do?", context: "orchestrator links the findings",
};


function PipelineStrip({ steps, engine }: { steps: Step[]; engine?: string }) {
  return (
    <div className="card strip-card">
      <div className="card-title"><div><h3>Orchestrator</h3><p>Runs each agent's real code on this window, in order{engine ? ` (${engine})` : ""}, and checks every hand-off</p></div></div>
      <ol className="strip">
        {steps.map((s, i) => (
          <li key={s.id} className={`st st-${s.status}`}>
            <span className="st-n">{i === 0 ? "▶" : i === steps.length - 1 ? "∑" : i}</span>
            <div className="st-body">
              <b>{s.name}</b>
              <span className="st-role">{STEP_ROLE[s.id]}</span>
              <span className="st-head">{s.status === "running" ? "running…" : s.status === "waiting" ? "waiting" : s.headline ?? s.status}</span>
              {s.seconds != null && s.status !== "waiting" && <span className="st-sec mono">{s.seconds.toFixed(1)} s</span>}
              {s.errors?.length ? <span className="st-err">{s.errors[s.errors.length - 1]}</span> : null}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

type LogLine = { event_id: string; ts: string; level: string; service: string; host: string; message: string };

function Ticker({ runId, finished }: { runId: string; finished: boolean }) {
  const [lines, setLines] = useState<LogLine[]>([]);
  const [total, setTotal] = useState(0);
  const [shown, setShown] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let live_ = true;
    setLines([]); setShown(0); setTotal(0);
    (async () => {
      let off = 0;
      for (let k = 0, waits = 0; k < 20 && live_;) {      // up to 8,000 lines for the ticker
        try {
          const r = await live.lines(runId, off, 400);
          if (!live_) return;
          if (r.pending) { if (++waits > 60) return; await new Promise((ok) => setTimeout(ok, 500)); continue; }
          k++;
          setTotal(r.total);
          setLines((x) => [...x, ...r.lines]);
          off += r.lines.length;
          if (!r.lines.length || off >= r.total) return;
        } catch { k++; await new Promise((ok) => setTimeout(ok, 800)); }
      }
    })();
    return () => { live_ = false; };
  }, [runId]);
  useEffect(() => {
    if (!lines.length) return;
    const t = setInterval(() => setShown((n) => Math.min(lines.length, n + Math.max(2, Math.ceil((finished ? 40 : 1) * lines.length / 140)))), 90);
    return () => clearInterval(t);
  }, [lines.length, finished]);
  const visible = lines.slice(Math.max(0, shown - 14), shown);
  const errors = lines.slice(0, shown).filter((l) => ["ERROR", "FATAL"].includes(l.level)).length;
  const now = visible.length ? visible[visible.length - 1].ts : "";
  return (
    <div className="card ticker-card">
      <div className="card-title">
        <div><h3>Log replay</h3><p>Real recorded lines, played back fast</p></div>
        <div className="ticker-stats mono"><span>{now ? now.slice(5, 19).replace("T", " ") : "—"}</span>
          <span>{fmt(shown, "int")} / {fmt(total, "int")} lines</span><span className="err">{fmt(errors, "int")} error/fatal</span></div>
      </div>
      <div className="ticker" ref={box} aria-live="off">
        {!lines.length ? <p className="muted small">Loading the window…</p> : visible.map((l) => (
          <div key={l.event_id} className={`tl lv-${l.level}`}>
            <span className="mono t">{l.ts.slice(11, 19)}</span><span className={`lvl lvl-${l.level}`}>{l.level}</span>
            <span className="mono svc">{l.service}</span><span className="msg">{l.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function WindowChart({ w }: { w: WindowView }) {
  const data = useMemo(() => {
    const risk = new Map(w.risk.map((r) => [parseT(r.t.slice(0, 19)), r.risk]));
    return w.activity.map((a) => {
      const t = parseT(a.t.slice(0, 19));
      const r = risk.get(t + 5 * 60000) ?? risk.get(t);
      return { t, lines: a.lines, errors: a.errors, risk: r };
    });
  }, [w]);
  const hi = w.risk_thresholds.High;
  return (
    <div className="card">
      <div className="card-title"><div><h3>Events, anomalies and risk in the window</h3>
        <p>Bars: error lines per 5 min · grey: all lines · shaded: anomalies found · orange: highest predicted risk (right axis)</p></div>
        <div className="legend"><span><i style={{ background: "#14181d" }} />Error lines</span><span><i style={{ background: "#ff6a00" }} />Risk</span>
          <span><i style={{ background: "#b42318", opacity: 0.25 }} />Anomaly</span></div></div>
      <div style={{ height: 240 }}>
        <ResponsiveContainer>
          <ComposedChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="#e4e8ec" vertical={false} />
            <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={(x) => new Date(x).toISOString().slice(11, 16)}
              tick={{ fontSize: 11, fontFamily: "IBM Plex Mono", fill: "#5a6470" }} tickLine={false} axisLine={{ stroke: "#d5dae0" }} minTickGap={30} />
            <YAxis yAxisId="l" width={44} tick={{ fontSize: 11, fontFamily: "IBM Plex Mono", fill: "#5a6470" }} tickLine={false} axisLine={false} />
            <YAxis yAxisId="r" orientation="right" domain={[0, 1]} width={40} tickFormatter={(x) => `${Math.round(x * 100)}%`}
              tick={{ fontSize: 11, fontFamily: "IBM Plex Mono", fill: "#c24f00" }} tickLine={false} axisLine={false} />
            {w.anomalies.map((a) => (
              <ReferenceArea key={a.id} yAxisId="l" x1={parseT(a.start.slice(0, 19))} x2={Math.max(parseT(a.end.slice(0, 19)), parseT(a.start.slice(0, 19)) + 300000)}
                fill={a.severity === "High" ? "#b42318" : a.severity === "Medium" ? "#94600a" : "#5a6470"} fillOpacity={0.14}
                label={{ value: `${a.severity} ${a.signal ?? ""}`, position: "insideTop", fontSize: 10, fontFamily: "IBM Plex Mono", fill: "#b42318" }} />
            ))}
            <Area yAxisId="l" dataKey="lines" type="monotone" stroke="#8a939d" fill="#8a939d" fillOpacity={0.12} strokeWidth={1} isAnimationActive={false} />
            <Bar yAxisId="l" dataKey="errors" fill="#14181d" isAnimationActive={false} />
            {hi != null && <ReferenceLine yAxisId="r" y={hi} stroke="#c24f00" strokeDasharray="4 3"
              label={{ value: `High risk ${Math.round(hi * 100)}%`, position: "insideTopLeft", fontSize: 10, fontFamily: "IBM Plex Mono", fill: "#c24f00" }} />}
            <Line yAxisId="r" dataKey="risk" type="stepAfter" stroke="#ff6a00" strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />
            <Tooltip content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as any;
              return <div className="tip"><b className="mono">{new Date(p.t).toISOString().slice(11, 16)}</b>
                <span>{fmt(p.lines, "int")} lines · {fmt(p.errors, "int")} errors</span>{p.risk != null && <span>risk {fmt(p.risk, "pct")}</span>}</div>;
            }} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function AskBox({ ds, runId, examples }: { ds: string; runId?: string; examples: string[] }) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<AskResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function ask(text: string) {
    if (!text.trim() || busy) return;
    setBusy(true); setErr(null); setQ(text);
    try { setRes(await live.ask(text, ds, runId)); } catch (e: any) { setErr(apiDown(String(e.message)) ? "The LogPulse API is not running." : String(e.message)); }
    finally { setBusy(false); }
  }
  return (
    <div className="card askbox">
      <div className="card-title"><div><h3>Ask the advisor</h3><p>The LLM reads your question; the orchestrator collects the agents' evidence; the LLM words the answer from it only</p></div></div>
      <form className="ask-row" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Why did this fail, and what should we do first?" maxLength={1000} aria-label="Question" />
        <button className="btn primary" disabled={busy || !q.trim()}>{busy ? "Asking…" : "Ask"}</button>
      </form>
      <div className="ask-examples">{examples.map((x) => <button key={x} className="chip" onClick={() => ask(x)} disabled={busy}>{x}</button>)}</div>
      {err && <p className="err small">{err}</p>}
      {res && <AnswerView r={res} />}
    </div>
  );
}

export function AnswerView({ r, full }: { r: AskResult; full?: boolean }) {
  const e: Bundle = r.evidence;
  return (
    <div className="answer">
      <Markdown text={r.answer} />
      <div className="answer-meta small muted">
        <span>question read by <b>{r.parsed_by}</b></span><span>evidence collected by <b>the orchestrator</b>{e.found ? ` (${e.found})` : ""}</span>
        <span>answer worded by <b>{r.worded_by}</b></span><span>{r.seconds} s</span>
      </div>
      {r.notes.map((n) => <p key={n} className="small faint">{n}</p>)}
      {full && e.explanation && <EvidenceView e={e.explanation} proof={e.proof} />}
    </div>
  );
}

export function Live() {
  const { ds = "" } = useParams();
  const [presets, setPresets] = useState<Preset[] | null>(null);
  const [down, setDown] = useState<string | null>(null);
  const [pick, setPick] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [st, setSt] = useState<ReplayStatus | null>(null);
  const [startErr, setStartErr] = useState<string | null>(null);

  useEffect(() => {
    setRunId(null); setSt(null); setPick(null);
    live.presets().then((p) => { setPresets(p.presets[ds] ?? []); setPick((p.presets[ds] ?? [])[0]?.id ?? null); setDown(null); })
      .catch((e) => setDown(String(e.message)));
  }, [ds]);
  useEffect(() => {
    if (!runId) return;
    let stop = false;
    const tick = async () => {
      try {
        const s = await live.status(runId);
        if (stop) return;
        setSt(s);
        if (!["done", "error"].includes(s.stage)) setTimeout(tick, 700);
      } catch { if (!stop) setTimeout(tick, 1500); }
    };
    tick();
    return () => { stop = true; };
  }, [runId]);

  async function run() {
    if (!pick) return;
    setStartErr(null); setSt(null); setRunId(null);
    try { setRunId((await live.start(ds, pick)).run_id); } catch (e: any) { setStartErr(String(e.message)); }
  }

  const preset = presets?.find((p) => p.id === pick);
  const busy = !!runId && (!st || !["done", "error"].includes(st.stage));
  const res = st?.result;
  if (down) return <Empty title="The LogPulse API is not running">Start it with <code className="mono">docker compose up --build -d</code>. ({down})</Empty>;
  if (!presets) return <Loading h={300} />;

  return (
    <div className="page live">
      <section className="head">
        <div>
          <span className="eyebrow">Live demo · replay of real {ds.toUpperCase()} logs</span>
          <h1>Watch the agents work</h1>
          <p className="lede">Pick a window of the recorded logs. It is played back as if it were happening now, and the orchestrator runs
            every agent's real code on just that slice. The prediction model is the one trained earlier; it has never seen these windows.</p>
        </div>
      </section>

      <div className="presets">
        {presets.map((p) => (
          <button key={p.id} className={`preset${p.id === pick ? " on" : ""}`} onClick={() => setPick(p.id)} disabled={busy}>
            <b>{p.title}</b><span>{p.story}</span>
            <span className="mono small muted">{p.start.slice(0, 10)} · {p.start.slice(11)}–{p.end.slice(11)}</span>
          </button>
        ))}
        <div className="run-col">
          <button className="btn primary big" onClick={run} disabled={!pick || busy}>{busy ? "Running…" : runId ? "Run again" : "▶ Run"}</button>
          {st?.seconds != null && <span className="small muted">whole pipeline: {duration(st.seconds)}</span>}
          {startErr && <span className="err small">{startErr}</span>}
        </div>
      </div>

      {runId && (
        <>
          <div className="grid live-top">
            <Ticker runId={runId} finished={st?.stage === "done"} />
            {st ? <PipelineStrip steps={st.steps} engine={st.orchestrator?.engine} /> : <Loading h={260} />}
          </div>
          {st?.stage === "error" && <Empty title="The run failed">{st.error}</Empty>}
          {res && (
            <>
              <WindowChart w={res.window} />
              {res.main ? <EvidenceView e={res.main} proof={res.proof} /> :
                <Empty title="No incident in this window">The agents found nothing to group into an incident here.</Empty>}
              {res.incidents.length > 1 && <p className="small muted">Also in this window: {res.incidents.slice(1).map((i) =>
                `${i.id} (${i.root_cause} at ${i.where}, ${i.confidence})`).join("; ")}</p>}
              <AskBox ds={ds} runId={runId} examples={["Why did this fail?", "What should we do first, and does it need approval?",
                "Did the prediction agent see it coming?", "How sure are you about the root cause?"]} />
            </>
          )}
        </>
      )}
      {!runId && preset && <p className="muted small">Window: {preset.start} to {preset.end} ({preset.incident} in the full run).</p>}
    </div>
  );
}
