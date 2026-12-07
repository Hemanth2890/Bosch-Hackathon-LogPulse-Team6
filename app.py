"""LogPulse Day 1 dashboard.    streamlit run app.py

Reads only what the LangGraph run wrote to data/processed (run `python run_day1.py` first).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent
PROC = ROOT / "data" / "processed"
SEV_COLORS = {"INFO": "#c9d6e3", "WARN": "#fbb315", "ERROR": "#f18a59", "CRITICAL": "#dc3c3d"}
INC_COLORS = {"SEV1": "#dc3c3d", "SEV2": "#f18a59", "SEV3": "#fbb315", "SEV4": "#c2c2c2"}

st.set_page_config(page_title="LogPulse", layout="wide")


@st.cache_data
def load_json(p: str):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@st.cache_data
def load_pq(p: str) -> pd.DataFrame:
    return pd.read_parquet(p)


from logpulse.registry import load_registry  # noqa: E402

systems = [k for k in load_registry() if (PROC / k / "analysis.json").exists()]  # registry order, BGL first
if not systems:
    st.error("No results yet. Run:  python run_day1.py")
    st.stop()
A = {s: load_json(str(PROC / s / "analysis.json")) for s in systems}
SEV = load_json(str(PROC / "severity_eval.json"))
TRACE = load_json(str(PROC / "run_trace.json")) if (PROC / "run_trace.json").exists() else {}

st.title("LogPulse · Day 1 — the system's eyes")
st.caption("Multi-agent log analysis orchestrated by LangGraph · ingestion → severity classification → "
           "anomaly detection → incidents → early signals")

tab_over, tab_sys, tab_inc, tab_sig, tab_sev, tab_agents = st.tabs(
    ["Overview", "Explore a system", "Incidents", "Early signals", "Severity classifier", "Agents (LangGraph)"])

# --------------------------------------------------------------------------- overview
with tab_over:
    incs = [i for a in A.values() for i in a["incidents"]]
    c = st.columns(5)
    c[0].metric("Systems", len(A))
    c[1].metric("Log lines", f"{sum(a['exploration']['lines'] for a in A.values()):,}")
    c[2].metric("Severity accuracy (unseen templates)", f"{SEV['unseen_template_cv']['accuracy']:.0%}")
    c[3].metric("SEV1 / SEV2 incidents", f"{sum(i.get('severity') == 'SEV1' for i in incs)} / "
                                         f"{sum(i.get('severity') == 'SEV2' for i in incs)}")
    if SEV.get("gold_critical"):
        c[4].metric("BGL alert F1", f"{SEV['gold_critical']['f1']:.2f}",
                    f"{SEV['gold_critical']['f1'] - SEV['bgl_native_fatal_baseline']['f1']:+.2f} vs native FATAL")

    dist = pd.DataFrame(SEV["predicted_distribution"]).T[list(SEV_COLORS)]
    pct = dist.div(dist.sum(1), axis=0) * 100
    fig = go.Figure()
    for cls, col in SEV_COLORS.items():
        fig.add_bar(y=pct.index, x=pct[cls], name=cls, orientation="h", marker_color=col,
                    marker_line=dict(color="white", width=2), customdata=dist[cls],
                    hovertemplate="%{y} · " + cls + ": %{x:.1f}% (%{customdata:,} lines)<extra></extra>")
    fig.update_layout(barmode="stack", height=320, title="Event severity per system", xaxis_title="% of lines",
                      margin=dict(l=10, r=10, t=80, b=10), legend=dict(orientation="h", y=1.02, yanchor="bottom",
                                                                         traceorder="normal"))
    st.plotly_chart(fig, use_container_width=True)

    rows = []
    for s, a in A.items():
        by = a["counts"]["by_severity"]
        rows.append({"system": a["name"], "category": a["category"], "lines": a["exploration"]["lines"],
                     "labels": a["exploration"]["labels"]["source"], "window": a["window"],
                     **{k: by.get(k, 0) for k in INC_COLORS}})
    st.subheader("Service health & risk ranking")
    st.dataframe(pd.DataFrame(rows).sort_values(["SEV1", "SEV2", "SEV3"], ascending=False),
                 hide_index=True, use_container_width=True)

# --------------------------------------------------------------------------- one system
with tab_sys:
    s = st.selectbox("System", systems, format_func=lambda k: f"{A[k]['name']} — {A[k]['category']}", key="sys")
    a, ex = A[s], A[s]["exploration"]
    st.info(a["why"])
    for f in a.get("summary", {}).get("facts", []):
        st.markdown(f"- {f}")
    w = load_pq(str(PROC / s / "windows.parquet"))
    fig = go.Figure()
    fig.add_bar(x=w["window_start"], y=w["log_count"], name="lines", marker_color="#257de0",
                hovertemplate="%{x}<br>%{y} lines<extra></extra>")
    for i in a["incidents"]:
        fig.add_vrect(x0=i["start"], x1=i["end"], fillcolor=INC_COLORS.get(i.get("severity"), "#ccc"),
                      opacity=0.25, line_width=0)
    fig.update_layout(height=260, title="Log volume per window (shaded = incidents)", margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(fig, use_container_width=True)
    fig2 = go.Figure()
    fig2.add_scatter(x=w["window_start"], y=w["error_count"], name="ERROR+ lines", line=dict(color="#dc3c3d", width=2))
    fig2.add_scatter(x=w["window_start"], y=w["warn_count"], name="WARN lines", line=dict(color="#d28e05", width=2))
    lab = w[w["label_count"] > 0]
    fig2.add_scatter(x=lab["window_start"], y=lab["label_count"], mode="markers", name=f"{ex['labels']['source']} anomalies",
                     marker=dict(color="#191919", size=8))
    fig2.update_layout(height=240, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified",
                       legend=dict(orientation="h", y=1.15))
    st.plotly_chart(fig2, use_container_width=True)
    if w["p95_latency_ms"].notna().any():
        fig3 = go.Figure(go.Scatter(x=w["window_start"], y=w["p95_latency_ms"], line=dict(color="#257de0", width=2)))
        fig3.update_layout(height=200, title="p95 latency (ms)", margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig3, use_container_width=True)
    c1, c2 = st.columns(2)
    c1.markdown("**Top templates**")
    c1.dataframe(pd.DataFrame(ex["templates"]["top"])[["count", "level", "severity_class", "template"]], hide_index=True)
    c2.markdown("**Most severe templates (classifier)**")
    c2.dataframe(pd.DataFrame(ex["templates"].get("critical_and_error", [])), hide_index=True)
    st.markdown("**Hotspots**")
    for k, rows in a["hotspots"].items():
        st.caption(k)
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

# --------------------------------------------------------------------------- incidents
with tab_inc:
    s2 = st.selectbox("System", systems, format_func=lambda k: A[k]["name"], key="inc_sys")
    sev_pick = st.multiselect("Severity", list(INC_COLORS), default=["SEV1", "SEV2", "SEV3"])
    incs = [i for i in A[s2]["incidents"] if i.get("severity") in sev_pick]
    st.dataframe(pd.DataFrame([{k: i.get(k) for k in ["id", "severity", "severity_points", "start", "duration", "lines",
                                                       "critical_lines", "error_lines", "detectors", "storm", "recurring"]}
                               for i in incs]), hide_index=True, use_container_width=True)
    for i in incs[:15]:
        with st.expander(f"{i['severity']} · {i['id']} · {i['start'][:19]} · {i['lines']} lines"):
            st.markdown(f"**{i['severity_meaning']}** — {i['severity_points']} points")
            for b in i["severity_breakdown"]:
                st.markdown(f"- {b}")
            st.markdown("**Why it was flagged:** " + "; ".join(i["reasons"]))
            st.markdown(f"**Services** {i['top_services']} · **entities** {i['top_entities']}")
            st.markdown("**Evidence (one line per distinct event, highest score first)**")
            st.code("\n".join(e["raw"] for e in i["evidence"]), language=None)
            if i["top_templates"]:
                st.dataframe(pd.DataFrame(i["top_templates"]), hide_index=True)

# --------------------------------------------------------------------------- early signals
with tab_sig:
    s3 = st.selectbox("System", systems, format_func=lambda k: A[k]["name"], key="sig_sys")
    sig = A[s3]["early_signals"]
    st.markdown(f"Failure onsets taken from **{sig['onset_source']}** ({sig['onsets']}); look-back **{sig['lookback']}**.")
    st.markdown("**Templates that show up before failures** (lift = how much more often than in a random interval)")
    tp = pd.DataFrame(sig["template_precursors"])
    if len(tp):
        st.dataframe(tp.drop(columns=["example"]), hide_index=True, use_container_width=True)
        for p in sig["template_precursors"][:3]:
            st.code(f"{p['example']['precursor_time']}  {p['example']['precursor_line']}\n   ... then ...\n"
                    f"{p['example']['failure_time']}  {p['example']['failure_line']}", language=None)
    st.markdown("**Metrics before failures vs normal windows**")
    st.dataframe(pd.DataFrame(sig["metric_precursors"]), hide_index=True, use_container_width=True)
    ev = A[s3]["evaluation"]
    st.markdown("**Evaluation**")
    if ev.get("caveat"):
        st.warning(ev["caveat"])
    st.json(ev, expanded=False)

# --------------------------------------------------------------------------- classifier
with tab_sev:
    st.markdown("One classifier puts every system's events on the same scale: **INFO · WARN · ERROR · CRITICAL**. "
                "It reads the message text, not the source's level field.")
    msg = st.text_input("Try a log message", "kernel: Out of memory: Killed process 4242 (java)")
    comp = st.text_input("Component (optional)", "")
    if msg:
        from logpulse.agents import SeverityAgent
        r = SeverityAgent().classify(msg, comp)
        st.markdown(f"### {r['severity']}  ·  confidence {r['confidence']:.0%}")
        st.bar_chart(pd.Series(r["probabilities"]))
        st.markdown("Drivers: " + ", ".join(f"`{d['feature']}`" for d in r["drivers"]))
    cv = SEV["unseen_template_cv"]
    c1, c2 = st.columns(2)
    c1.markdown("**Cross-validation on unseen templates**")
    c1.dataframe(pd.DataFrame(cv["per_class"]).T.round(3))
    cm = pd.DataFrame(cv["confusion_matrix"], index=[f"true {c}" for c in SEV_COLORS], columns=[f"pred {c}" for c in SEV_COLORS])
    c2.markdown("**Confusion matrix (lines)**")
    c2.dataframe(cm)
    st.markdown("**Leave-one-system-out** (train on 5 systems, classify the 6th)")
    st.dataframe(pd.DataFrame(SEV["leave_one_system_out"]).T, use_container_width=True)
    if SEV.get("gold_critical"):
        st.markdown("**BGL ground truth: real alerts**")
        st.dataframe(pd.DataFrame({"native level = FATAL": SEV["bgl_native_fatal_baseline"],
                                   "classifier = CRITICAL": SEV["gold_critical"]}).T, use_container_width=True)

# --------------------------------------------------------------------------- agents
with tab_agents:
    st.markdown("The pipeline is a **LangGraph `StateGraph`**: per-system branches run in parallel (`Send`), the "
                "severity agent joins them, failures are isolated per branch, and a fallback route keeps the run "
                "alive if the classifier fails. See `docs/LANGGRAPH.md`.")
    mmd = ROOT / "reports" / "langgraph_day1.mmd"
    if mmd.exists():
        st.code(mmd.read_text(encoding="utf-8"), language="mermaid")
    if TRACE:
        st.markdown(f"**Last run** — {TRACE.get('seconds')} s, source `{TRACE.get('source')}`")
        st.dataframe(pd.DataFrame(TRACE["trace"]), hide_index=True, use_container_width=True)
        if TRACE.get("errors"):
            st.error(TRACE["errors"])
