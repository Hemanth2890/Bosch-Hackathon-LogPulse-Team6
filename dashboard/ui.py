"""Look, formatting and shared building blocks for the LogPulse dashboard.

Design: a light, ruled engineering console. Colour carries meaning only: severity
(red/amber/slate), detection outcome against labels (green for early, ink for detected,
red for missed) and one ink-blue for interaction. Archivo for text, JetBrains Mono for log lines.
"""
from __future__ import annotations

import html
from typing import Iterable

import altair as alt
import pandas as pd
import streamlit as st

import data

INK, INK2, MUTED, LINE, WELL, PAPER = "#18202e", "#3b4558", "#687387", "#d5dae2", "#f4f6f9", "#ffffff"
ACCENT = "#1f4fbf"
SEV = {"High": ("#b42318", "#fbe9e7"), "Medium": ("#9a5b00", "#fcf0da"), "Low": ("#4d6280", "#e8edf4")}
OUTCOME = {"early": ("#0e7a5f", "#e1f3ed", "Caught early"), "detected": (INK2, WELL, "Detected"),
           "missed": ("#b42318", "#fbe9e7", "Missed")}
SEV_ORDER = ["High", "Medium", "Low"]
# early-warning types from the Agent: a real precursor, or an earlier failure still under way
WARNING = {"precursor": ("#0e7a5f", "#e1f3ed", "Precursor"), "earlier_failure": (INK2, WELL, "Earlier failure")}

CSS = f"""
<style>
h1, h2, h3, h4 {{ font-stretch: 88%; letter-spacing: -0.012em; color: {INK}; }}
h1 {{ font-size: 2.05rem !important; padding: 0 0 0.1rem 0 !important; }}
h2 {{ font-size: 1.25rem !important; padding-top: 1.4rem !important; }}
h3 {{ font-size: 1.02rem !important; }}
.block-container {{ padding-top: 2rem; max-width: 1320px; }}
[data-testid="stSidebar"] {{ border-right: 1px solid {LINE}; }}
.lp-pill {{ display:inline-block; padding:0 8px; border-radius:4px; font-size:0.76rem; font-weight:600;
           line-height:1.7; white-space:nowrap; vertical-align:1px; }}
.lp-id {{ font-family:"JetBrains Mono",ui-monospace,Consolas,monospace; font-size:0.78rem; color:{MUTED}; }}
.lp-sub {{ color:{INK2}; font-size:0.95rem; margin:-0.35rem 0 1.1rem; max-width:78ch; }}
.lp-note {{ color:{MUTED}; font-size:0.84rem; }}
.lp-stats {{ display:flex; flex-wrap:wrap; gap:0; border-top:1px solid {LINE}; border-bottom:1px solid {LINE};
            margin:0.4rem 0 1.2rem; }}
.lp-stat {{ padding:10px 22px 10px 0; margin-right:22px; border-right:1px solid {LINE}; }}
.lp-stat:last-child {{ border-right:none; }}
.lp-stat b {{ display:block; font-size:1.55rem; font-weight:650; font-stretch:88%; color:{INK};
             font-variant-numeric:tabular-nums; line-height:1.15; }}
.lp-stat span {{ color:{MUTED}; font-size:0.8rem; }}
.lp-log {{ font-family:"JetBrains Mono",ui-monospace,Consolas,monospace; font-size:0.78rem; line-height:1.55;
          background:{WELL}; border:1px solid {LINE}; border-radius:4px; padding:8px 10px; overflow-x:auto;
          white-space:pre-wrap; overflow-wrap:anywhere; color:{INK}; }}
.lp-log > span {{ display:block; padding-left:2ch; text-indent:-2ch; }}
.lp-log .ev {{ background:#fff4cf; display:block; margin:0 -10px; padding:0 10px; }}
.lp-log .meta {{ color:{MUTED}; }}
.lp-kv {{ display:grid; grid-template-columns:max-content 1fr; gap:4px 18px; font-size:0.9rem; margin:0; }}
.lp-kv dt {{ color:{MUTED}; }} .lp-kv dd {{ margin:0; }}
.lp-list {{ margin:0.2rem 0 0.6rem 0; padding-left:1.1rem; }} .lp-list li {{ margin-bottom:2px; }}
.lp-section {{ border-top:1px solid {LINE}; padding-top:0.6rem; margin-top:1rem; }}
.lp-empty {{ border:1px dashed {LINE}; border-radius:6px; padding:18px 20px; background:{PAPER}; max-width:80ch; }}
.lp-empty h4 {{ margin:0 0 6px 0; }}
.lp-verdict {{ border-left:3px solid {INK}; padding:6px 0 6px 14px; margin:0.3rem 0 1rem; max-width:82ch; }}
.lp-verdict.bad {{ border-left-color:#b42318; }} .lp-verdict.good {{ border-left-color:#0e7a5f; }}
.lp-verdict b {{ display:block; margin-bottom:2px; }}
.lp-bars {{ display:grid; gap:5px 10px; align-items:center; margin:4px 0 8px; font-size:0.9rem; }}
.lp-bars .track {{ height:8px; background:{WELL}; border-radius:2px; }}
.lp-bars .track div {{ height:8px; border-radius:2px; }}
.lp-bars b {{ text-align:right; font-variant-numeric:tabular-nums; font-weight:600; }}
</style>
"""


def setup() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def md(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


# ---------------------------------------------------------------- formatting

def ts(v, seconds: bool = False) -> str:
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return "—"
    return pd.Timestamp(v).strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def day(v) -> str:
    return pd.Timestamp(v).strftime("%d %b %Y")


def num(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:,}"


def dur(seconds: float | None) -> str:
    if seconds is None or pd.isna(seconds):
        return "—"
    s = float(seconds)
    if s < 10:
        return f"{s:.1f} s"
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return f"{s / 60:.0f} min"
    if s < 172800:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} days"


def pill(text: str, fg: str, bg: str) -> str:
    return f'<span class="lp-pill" style="color:{fg};background:{bg}">{html.escape(text)}</span>'


def sev(s: str) -> str:
    fg, bg = SEV.get(s, (INK2, WELL))
    return pill(s, fg, bg)


def warning(t: str) -> str:
    fg, bg, text = WARNING.get(t, (INK2, WELL, t))
    return pill(text, fg, bg)


def hbars(rows: Iterable[tuple[str, str, float, str]], label_w: int = 150) -> None:
    """Horizontal bars: (label html, value text, share 0..1, colour)."""
    md(f'<div class="lp-bars" style="grid-template-columns:{label_w}px 1fr 64px">' + "".join(
        f'<span>{label}</span><div class="track"><div style="width:{max(min(share, 1), 0) * 100:.1f}%;'
        f'background:{color}"></div></div><b>{value}</b>' for label, value, share, color in rows) + "</div>")


def verdict(title: str, body: str, tone: str = "") -> None:
    md(f'<div class="lp-verdict {tone}"><b>{esc(title)}</b>{body}</div>')


def outcome(o: str) -> str:
    fg, bg, text = OUTCOME[o]
    return pill(text, fg, bg)


def esc(s) -> str:
    return html.escape(str(s))


def stats(items: Iterable[tuple[str, str]]) -> None:
    md('<div class="lp-stats">' + "".join(f'<div class="lp-stat"><b>{v}</b><span>{esc(k)}</span></div>'
                                          for k, v in items) + "</div>")


def kv(rows: Iterable[tuple[str, str]]) -> None:
    md('<dl class="lp-kv">' + "".join(f"<dt>{esc(k)}</dt><dd>{v}</dd>" for k, v in rows) + "</dl>")


def bullets(items: Iterable[str]) -> None:
    md('<ul class="lp-list">' + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>")


def empty(title: str, body: str) -> None:
    md(f'<div class="lp-empty"><h4>{esc(title)}</h4><div>{body}</div></div>')


def unavailable(e: Exception) -> None:
    st.error(str(e), icon=":material/database_off:")


# ---------------------------------------------------------------- page context

def dataset() -> str:
    ds = st.session_state.get("ds")
    av = data.available()
    return ds if ds in av else (av[0] if av else "bgl")


def ds_name(ds: str) -> str:
    return data.DATASETS[ds]["name"]


def go(page: str, **state) -> None:
    for k, v in state.items():
        st.session_state[k] = v
    st.switch_page(page)


# ---------------------------------------------------------------- log lines

def log_block(rows: pd.DataFrame, highlight: Iterable[str] = ()) -> None:
    """Raw lines as an engineer reads them: time, id, raw text. Highlighted lines are evidence."""
    hl = set(highlight)
    if hl and hl >= set(rows["event_id"]):  # every line is evidence: highlighting adds nothing
        hl = set()
    out = []
    for r in rows.itertuples():
        cls = ' class="ev"' if r.event_id in hl else ""
        out.append(f'<span{cls}><span class="meta">{esc(r.event_id)}</span>  {esc(r.raw)}</span>')
    md('<div class="lp-log">' + "\n".join(out) + "</div>")


EVENT_TABLE = {"ts": "Time", "level": "Level", "service": "Service", "host": "Host", "message": "Message",
               "label": "Label", "event_id": "Event"}
EVENT_COLCFG = {"Time": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm:ss", width="medium"),
                "Message": st.column_config.TextColumn(width="large")}


def event_table(df: pd.DataFrame) -> pd.DataFrame:
    t = df[[c for c in EVENT_TABLE if c in df]].copy()
    if "label" in t:
        t["label"] = t["label"].map({1: "Anomalous", 0: "Normal"}).fillna("Unknown")
    return t.rename(columns=EVENT_TABLE)


def event_detail(e: dict) -> None:
    label = {1: "Anomalous", 0: "Normal"}.get(None if pd.isna(e.get("label")) else int(e["label"]), "Unknown")
    if e.get("label_type"):
        label += f" ({e['label_type']})"
    kv([("Event", f'<span class="lp-id">{esc(e["event_id"])}</span>'),
        ("Time", ts(e["ts"], True)),
        ("Service", esc(e.get("service") or "—") + (f' / {esc(e["component"])}' if e.get("component") else "")),
        ("Level", esc(e.get("level"))),
        ("Host", esc(e.get("host") or "—")),
        ("Entity", f'<span class="lp-id">{esc(e.get("entity_id") or "—")}</span>'),
        ("Message type", f'<span class="lp-id">{esc(e.get("template_id"))}</span> {esc(e.get("template") or "")}'),
        ("Label", esc(label)),
        ("Source", f'<span class="lp-id">{esc(e.get("source_file"))} line {e.get("line_no")}</span>')])
    md(f'<div class="lp-log" style="margin-top:10px;white-space:pre-wrap">{esc(e.get("raw") or "")}</div>')


# ---------------------------------------------------------------- charts

def _x(t0, t1, title=None):
    span = pd.Timestamp(t1) - pd.Timestamp(t0)
    fmt = "%b %d" if span > pd.Timedelta(days=4) else "%b %d %H:%M"
    return alt.X("t:T", title=title, scale=alt.Scale(domain=[pd.Timestamp(t0), pd.Timestamp(t1)]),
                 axis=alt.Axis(grid=False, labelColor=MUTED, tickColor=LINE, domainColor=LINE, format=fmt,
                               labelOverlap=True, tickCount=8))


def activity_strip(win: pd.DataFrame, anoms: pd.DataFrame, gt: pd.DataFrame, bins: int = 360) -> alt.VConcatChart:
    """Log activity across the whole record, with the Agent's anomalies and the labelled incidents
    on separate lanes, so detections can be read against the truth."""
    w = win[["window_start", "n_events", "n_error"]].copy()
    t0, t1 = win["window_start"].min(), win["window_end"].max()
    freq = max((t1 - t0) / bins, pd.Timedelta(win["window_end"].iloc[0] - win["window_start"].iloc[0]))
    w = w.set_index("window_start").resample(freq).sum().reset_index().rename(columns={"window_start": "t"})
    w["Other lines"] = w["n_events"] - w["n_error"]
    w = w.rename(columns={"n_error": "Error and fatal lines"})
    long = w.melt(id_vars=["t", "n_events"], value_vars=["Error and fatal lines", "Other lines"], var_name="kind", value_name="n")
    bars = alt.Chart(long).mark_bar(binSpacing=0).encode(
        x=_x(t0, t1),
        y=alt.Y("n:Q", stack="zero", title=None,
                axis=alt.Axis(labelColor=MUTED, gridColor="#e6e9ef", domain=False, tickCount=3, format="~s")),
        color=alt.Color("kind:N", scale=alt.Scale(domain=["Error and fatal lines", "Other lines"], range=[INK, "#bcc5d3"]),
                        legend=alt.Legend(orient="top", title=None, labelColor=INK2)),
        order=alt.Order("kind:N", sort="ascending"),
        tooltip=[alt.Tooltip("t:T", title="From", format="%Y-%m-%d %H:%M"),
                 alt.Tooltip("n_events:Q", title="Lines", format=",")],
    ).properties(height=150)

    a = anoms.assign(t=anoms["start"], lane="Agent anomalies")
    ticks = alt.Chart(a).mark_tick(thickness=1.6, size=18).encode(
        x=alt.X("t:T", scale=alt.Scale(domain=[t0, t1]), axis=None),
        y=alt.Y("lane:N", title=None, axis=alt.Axis(labelColor=INK2, ticks=False, domain=False, labelLimit=140)),
        color=alt.Color("severity:N", scale=alt.Scale(domain=SEV_ORDER, range=[SEV[s][0] for s in SEV_ORDER]),
                        legend=alt.Legend(orient="right", title=None, labelColor=INK2, symbolType="stroke")),
        tooltip=[alt.Tooltip("anomaly_id:N", title="Anomaly"), alt.Tooltip("severity:N"),
                 alt.Tooltip("t:T", title="Start", format="%Y-%m-%d %H:%M"), alt.Tooltip("explanation:N", title="Why")],
    ).properties(height=26)

    layers = [bars, ticks]
    if len(gt):
        g = gt.assign(t=gt["start"], t2=gt["end"] + pd.Timedelta(minutes=1), lane="Labelled incidents")
        truth = alt.Chart(g).mark_tick(thickness=1.6, size=18, color="#0e7a5f").encode(
            x=alt.X("t:T", scale=alt.Scale(domain=[t0, t1]), axis=None),
            y=alt.Y("lane:N", title=None, axis=alt.Axis(labelColor=INK2, ticks=False, domain=False, labelLimit=140)),
            tooltip=[alt.Tooltip("incident_id:N", title="Incident"), alt.Tooltip("t:T", title="Start", format="%Y-%m-%d %H:%M"),
                     alt.Tooltip("label_type:N", title="Alert type"), alt.Tooltip("n_events:Q", title="Labelled lines")],
        ).properties(height=26)
        layers.append(truth)
    return (alt.vconcat(*layers, spacing=2).resolve_scale(color="independent")
            .configure_view(stroke=None).configure(font="Archivo"))


SIGNAL_METRIC = {"latency": ("latency_p95_ms", "p95 latency (ms)"), "error_rate": ("error_rate", "Error rate"),
                 "fatal_events": ("n_fatal", "Fatal lines"), "error_events": ("n_error", "Error lines"),
                 "volume": ("n_events", "Lines"), "new_template": ("n_new_templates", "New message types"),
                 "warnings": ("n_warn", "Warning lines"), "timeouts": ("f_n_timeout", "Timeout lines"),
                 "http_5xx": ("n_status_5xx", "HTTP 5xx"), "template_mix": ("if_score", "Isolation Forest score")}


def baseline_chart(win: pd.DataFrame, a: dict, history: int, around: int = 48) -> alt.LayerChart | None:
    """The anomaly's main metric around its window, against the baseline the statistical detector
    used. When the Agent publishes it (mean_<metric>, std_<metric>), that exact past-only mean and
    the mean + 3 std line are drawn; otherwise the past-only rolling median is recomputed."""
    metric, title = SIGNAL_METRIC.get(a["signal"], (None, None))
    if metric is None or metric not in win:
        return None
    own = f"mean_{metric}" in win and f"std_{metric}" in win
    w = win[["window_start", "window_end", metric]].copy()
    if own:
        w["baseline"] = win[f"mean_{metric}"]
        w["upper"] = win[f"mean_{metric}"] + 3 * win[f"std_{metric}"]
        base_title = f"Mean of previous {history} windows"
    else:
        w["baseline"] = w[metric].shift(1).rolling(history, min_periods=5).median()
        w["upper"] = float("nan")
        base_title = f"Median of previous {history} windows"
    i = int(w["window_start"].searchsorted(a["start"]))
    w = w.iloc[max(0, i - around):i + around // 2]
    if w.empty:
        return None
    # the Agent drops long silent gaps from the window table; reindex so the line breaks there
    step = w["window_end"].iloc[0] - w["window_start"].iloc[0]
    w = (w.set_index("window_start")[[metric, "baseline", "upper"]]
         .reindex(pd.date_range(w["window_start"].min(), w["window_start"].max(), freq=step))
         .rename_axis("t").reset_index())
    span = pd.DataFrame({"t": [a["start"]], "t2": [max(a["end"], a["start"] + step)]})
    band = (alt.Chart(span).mark_rect(color="#fbe9e7", opacity=0.9).encode(x="t:T", x2="t2:T")
            + alt.Chart(span).mark_rule(color=SEV["High"][0], strokeWidth=1).encode(x="t:T"))
    x = alt.X("t:T", title=None, axis=alt.Axis(grid=False, labelColor=MUTED, format="%b %d %H:%M", labelOverlap=True))
    tips = [alt.Tooltip("t:T", format="%Y-%m-%d %H:%M"), alt.Tooltip(f"{metric}:Q", title=title, format=",.3~f"),
            alt.Tooltip("baseline:Q", title=base_title, format=",.3~f")]
    if own:
        tips.append(alt.Tooltip("upper:Q", title="Mean + 3 std", format=",.3~f"))
    val = alt.Chart(w).mark_line(color=INK, strokeWidth=1.6, interpolate="step-after").encode(
        x=x, y=alt.Y(f"{metric}:Q", title=title, axis=alt.Axis(labelColor=MUTED, titleColor=MUTED, gridColor="#e6e9ef")),
        tooltip=tips)
    base = alt.Chart(w).mark_line(color=ACCENT, strokeDash=[4, 3], strokeWidth=1.3, interpolate="step-after").encode(
        x="t:T", y="baseline:Q")
    layers = band + val + base
    if own:
        layers += alt.Chart(w).mark_line(color=ACCENT, strokeDash=[1, 3], strokeWidth=1, opacity=0.7,
                                         interpolate="step-after").encode(x="t:T", y="upper:Q")
    return layers.properties(height=200).configure_view(stroke=None).configure(font="Archivo")


def early_warning_verdict(ew: dict) -> None:
    """The Agent's own test of its early warnings: precursor alerts against a random-moment baseline."""
    if not ew or not ew.get("incidents"):
        return
    horizon = dur(pd.Timedelta(ew["horizon"]).total_seconds()) if ew.get("horizon") else "the hour"
    beats = ew.get("verdict") == "precursor alerts beat chance"
    none = not ew.get("precursor")
    title = ("No anomaly came before a failure while the system still looked healthy" if none else
             "Early warnings beat chance" if beats else "Early warnings do not beat chance")
    pre = (f'{ew["precursor"]} of {ew["incidents"]} incidents ({ew["precursor_pct"]}%) had an anomaly in the '
           f'{horizon} before them while the system still looked healthy')
    if ew.get("median_lead_min_precursor") is not None:
        pre += f', a median {ew["median_lead_min_precursor"]} min ahead'
    chance = "."
    if ew.get("chance_pct") is not None:
        chance = f'. At a random healthy moment the same kind of alert is present {ew["chance_pct"]}% of the time'
        chance += "." if none else f' ({ew["precursor_vs_chance"]}x chance; the Agent requires 1.5x).'
    other = (f' Another {ew["earlier_failure"]} were preceded by an earlier labelled failure, which is a failure '
             'still under way, not a warning.' if ew.get("earlier_failure") else "")
    advice = ("" if beats or none else
              " The Agent's verdict: do not present these as early warnings.")
    verdict(title, f'<span class="lp-note" style="font-size:0.9rem;color:{INK2}">{esc(pre + chance + other + advice)}</span>',
            "good" if beats else ("" if none else "bad"))


# ---------------------------------------------------------------- Day 2 agents

DONE = {"Pass": ("#0e7a5f", "#e1f3ed"), "Fail": ("#b42318", "#fbe9e7"), "Unverified": (INK2, WELL)}


def definition_of_done(report: dict, playbook: str) -> None:
    """The agent's own definition-of-done checks: Pass / Fail / Unverified with the evidence for each."""
    d = (report or {}).get("definition_of_done")
    if not d:
        return
    s = d["summary"]
    with st.expander(f"Definition of done ({playbook}): {s['Pass']} pass, {s['Fail']} fail, "
                     f"{s['Unverified']} unverified", expanded=bool(s["Fail"])):
        md('<dl class="lp-kv">' + "".join(
            f"<dt>{pill(c['status'], *DONE[c['status']])}</dt><dd><b>{esc(c['check'])}</b><br>{esc(c['evidence'])}</dd>"
            for c in d["checks"]) + "</dl>")
        st.caption("Checked by the agent after every run. Unverified: the data needed to decide is missing. "
                   "A Fail is shown, not hidden.")
