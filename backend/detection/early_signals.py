"""Early-warning signals with evidence (Milestone 2): what shows up BEFORE failures?

Failure onsets = ground-truth incident starts (labels) or, without labels, ERROR+ events
after a quiet period. For each onset, look back `lookback`:
  template precursors  templates far more common there than in a random slot (lift),
                       with support, median lead time and an example event_id. Only templates
                       whose median lead is >= min_lead_s and lift >= min_lift count: a message
                       that arrives in the same second as the failure is part of it, and one that
                       is barely more common than usual is routine, not a warning.
  metric precursors    window metrics just before onsets vs normal windows AND vs the same span
                       further back (2-4 look-backs earlier). Elevated = >= min_ratio x normal and
                       still rising (>= min_ratio x the earlier span); with evidence event_ids
                       from the onsets where the metric rose most
  early_warnings       per ground-truth incident: the first detected anomaly that came BEFORE it
                       (>= 1 window ahead, within `horizon`), its lead time and evidence, compared
                       with the CHANCE that a random normal moment has such an alert before it
Binary search on sorted timestamps -> scales to the full BGL."""
import json

import numpy as np
import pandas as pd

MAX_ONSETS = 3000
# metric -> per-event flag column from prepare(), used to pick evidence lines
METRIC_EVENTS = {"n_fatal": "_fat", "n_error": "_err", "n_warn": "_warn", "f_n_timeout": "_timeout", "f_n_restart": "_restart"}


def onsets(df: pd.DataFrame, gt: pd.DataFrame, lookback: pd.Timedelta) -> tuple[pd.Series, str]:
    if gt is not None and len(gt):
        s = pd.Series(pd.to_datetime(gt["start"]).sort_values().to_numpy())
        return s[s.diff().isna() | (s.diff() > lookback)].reset_index(drop=True), "ground-truth incidents"
    e = df.loc[df["_err"], "ts"]
    return (e[e.diff().isna() | (e.diff() > lookback)].reset_index(drop=True),
            "ERROR+ events after a quiet period (no ground truth)")


def template_precursors(df: pd.DataFrame, on: pd.Series, lookback: pd.Timedelta, top: int = 10,
                        min_lead_s: float = 60.0, min_lift: float = 2.0) -> list[dict]:
    if on.empty:
        return []
    if len(on) > MAX_ONSETS:
        on = on.iloc[np.linspace(0, len(on) - 1, MAX_ONSETS).astype(int)].reset_index(drop=True)
    ts = df["ts"].to_numpy()
    codes, uniq = pd.factorize(df["template_id"].astype(str))
    slot = df["ts"].dt.floor(max(lookback, pd.Timedelta("1s")))
    base = pd.Series(slot.groupby(codes).nunique().to_numpy() / max(slot.nunique(), 1), index=np.unique(codes))
    lb = np.timedelta64(int(lookback.value), "ns")
    hits, ex = {}, {}
    for t0 in on.to_numpy():
        a, b = np.searchsorted(ts, t0 - lb), np.searchsorted(ts, t0)
        if b <= a:
            continue
        c, first = np.unique(codes[a:b], return_index=True)
        for code, fi in zip(c, first):
            hits.setdefault(int(code), []).append((t0 - ts[a + fi]) / np.timedelta64(1, "s"))
            ex.setdefault(int(code), a + fi)
    n = len(on)
    min_sup = 2 if n >= 20 else 1
    fail = (df["_pos"].groupby(codes).mean() >= 0.5) if df["_lab"].any() else (df["_err"].groupby(codes).mean() >= 0.5)
    first_row = pd.Series(np.arange(len(df))).groupby(codes).first()
    rows = []
    for code, leads in hits.items():
        b = float(base.get(code, 1e-9))
        lift = (len(leads) / n) / max(b, 1e-9)
        if len(leads) < min_sup or lift < min_lift or np.median(leads) < min_lead_s:
            continue
        r = df.iloc[first_row[code]]
        rows.append({"template_id": str(uniq[code]), "template": str(r["template"]), "service": str(r["service"]),
                     "support": len(leads), "onsets": n, "precedes_pct": round(100 * len(leads) / n, 1),
                     "baseline_pct": round(100 * b, 1), "lift": round(lift, 2),
                     "median_lead_s": round(float(np.median(leads)), 1), "is_failure_template": bool(fail.get(code, False)),
                     "example_event_id": str(df["event_id"].iloc[ex[code]])})
    rows.sort(key=lambda r: (r["is_failure_template"], -r["lift"] * np.log1p(r["support"])))
    return rows[:top]


def _metric_evidence(df, win, m, ow, window, lookback_windows, k=3, per=3) -> list[dict]:
    """For the k onsets whose look-back windows carry most of metric m: the first `per`
    matching events (earliest = most advance warning), excluding labelled failure lines."""
    col = METRIC_EVENTS.get(m)
    if df is None or col is None or col not in df:
        return []
    step = pd.Timedelta(window)
    vals = win[m].fillna(0).to_numpy()
    scored = []
    for i in set(int(x) for x in ow):
        lo = max(0, i - lookback_windows)
        if i > lo:
            scored.append((float(vals[lo:i].sum()), i))
    ts = df["ts"].to_numpy()
    out = []
    for total, i in sorted(scored, reverse=True)[:k]:
        if total <= 0:
            break
        onset_w = pd.Timestamp(win["window_start"].iloc[min(i, len(win) - 1)])
        a = np.searchsorted(ts, np.datetime64(onset_w - step * lookback_windows))
        b = np.searchsorted(ts, np.datetime64(onset_w))
        seg = df.iloc[a:b]
        seg = seg[seg[col] & ~seg["_pos"]] if "_pos" in seg else seg[seg[col]]
        if seg.empty:
            continue
        first = seg.head(per)
        out.append({"onset_window": str(onset_w), "count_before": int(total),
                    "lead_min": round((onset_w - first["ts"].iloc[0]).total_seconds() / 60, 1),
                    "event_ids": first["event_id"].astype(str).tolist()})
    return out


def metric_precursors(win: pd.DataFrame, on: pd.Series, window: str, lookback_windows: int, labelled: bool,
                      df: pd.DataFrame | None = None, min_ratio: float = 1.5) -> list[dict]:
    if on.empty:
        return []
    ws = win["window_start"].to_numpy()
    ow = np.searchsorted(ws, on.dt.floor(window).to_numpy())
    onset, pre, earlier = np.zeros(len(win), bool), np.zeros(len(win), bool), np.zeros(len(win), bool)
    L = lookback_windows
    for i in ow:
        if i < len(win):
            onset[i] = True
        pre[max(0, i - L):i] = True
        earlier[max(0, i - 4 * L):max(0, i - 2 * L)] = True     # the same span, further back
    pre &= ~onset
    earlier &= ~(pre | onset)
    quiet = (win["f_n_label_pos"] == 0) if labelled else (win["n_error"] == 0)
    normal = ~(pre | onset | earlier) & quiet.to_numpy()
    earlier &= quiet.to_numpy()
    out = []
    for m in ["n_error", "n_fatal", "n_warn", "n_events", "n_new_templates", "f_n_timeout", "f_n_restart", "latency_p95_ms", "n_status_4xx"]:
        if m not in win or win[m].isna().all() or not pre.any() or not normal.any():
            continue
        p, b = win.loc[pre, m].mean(), win.loc[normal, m].mean()
        if pd.isna(p) or pd.isna(b):
            continue
        ratio = p / b if b > 0 else (np.inf if p > 0 else 1.0)
        e = win.loc[earlier, m].mean() if earlier.any() else np.nan
        ramp = (p / e if e and e > 0 else (np.inf if p > 0 else 1.0)) if pd.notna(e) else np.nan
        # a precursor must be high just before failures AND higher than a little earlier:
        # a level that is already high an hour before is background, not a warning
        rising = bool(pd.notna(ramp) and ramp >= min_ratio)
        elevated = bool(ratio >= min_ratio) and rising
        out.append({"metric": m, "pre_failure_mean": round(float(p), 3), "normal_mean": round(float(b), 3),
                    "ratio": None if np.isinf(ratio) else round(float(ratio), 2),
                    "earlier_mean": None if pd.isna(e) else round(float(e), 3),
                    "ramp": None if pd.isna(ramp) or np.isinf(ramp) else round(float(ramp), 2),
                    "rising": rising, "elevated": elevated,
                    "evidence": _metric_evidence(df, win, m, ow, window, lookback_windows) if elevated else []})
    return sorted(out, key=lambda r: -(r["ratio"] or 1e9))


def early_warnings(incs: list[dict], gt: pd.DataFrame, window: str, horizon: pd.Timedelta) -> list[dict]:
    """For each ground-truth incident, the earliest detected anomaly that started at least one
    window before it and at most `horizon` before it.
      type "precursor"         the warning does not overlap any labelled incident: it came while
                               the system still looked healthy (a true early warning)
      type "earlier_failure"   the warning is itself an earlier labelled failure on the same system
                               (e.g. a first slow VM on the compute host before the next ones)
    Annotates each warning anomaly in `incs` with early_warning_for / lead_min."""
    if gt is None or not len(gt) or not incs:
        return []
    step = pd.Timedelta(window)
    g_start = pd.to_datetime(gt["start"]).to_numpy()
    g_end = pd.to_datetime(gt["end"]).to_numpy()
    st = np.array([np.datetime64(pd.Timestamp(i["start"])) for i in incs])
    en = np.array([np.datetime64(pd.Timestamp(i["end"])) for i in incs])
    order = np.argsort(st)
    st_sorted = st[order]
    out = []
    for gi, g in enumerate(gt.itertuples()):
        s0 = pd.Timestamp(g.start)
        latest = np.datetime64(s0.floor(window) - step)
        earliest = np.datetime64(s0 - horizon)
        a, b = np.searchsorted(st_sorted, earliest), np.searchsorted(st_sorted, latest, side="right")
        if b <= a:
            continue
        cands = []
        for j in order[a:b]:
            overl = bool(((g_start <= en[j]) & (g_end >= st[j])).any())
            cands.append((0 if not overl else 1, st[j], j))   # prefer true precursors, then earliest
        kind_rank, _, j = min(cands)
        w = incs[j]
        lead = (s0 - pd.Timestamp(w["start"])).total_seconds() / 60
        w.setdefault("early_warning_for", []).append(g.incident_id)
        w["lead_min"] = max(w.get("lead_min", 0.0), round(lead, 1))
        out.append({"incident_id": g.incident_id, "incident_start": str(s0),
                    "label_type": getattr(g, "label_type", None),
                    "warning_anomaly_id": w["anomaly_id"], "warning_start": str(pd.Timestamp(w["start"])),
                    "lead_min": round(lead, 1), "type": "precursor" if kind_rank == 0 else "earlier_failure",
                    "severity": w["severity"], "signal": w["signal"],
                    "explanation": (w["reasons"][0] if w["reasons"] else w["signal"])[:300],
                    "evidence_event_ids": list(w["evidence_event_ids"])})
    return out


def chance_rate(incs: list[dict], gt: pd.DataFrame, win: pd.DataFrame, window: str, horizon: pd.Timedelta,
                n: int = 2000, seed: int = 0) -> float | None:
    """% of random active, incident-free moments that have a non-incident anomaly in the same
    [t - horizon, t - 1 window] span. Early warnings are only real if they beat this."""
    if gt is None or not len(gt) or not incs:
        return None
    step = pd.Timedelta(window)
    gs, ge = pd.to_datetime(gt["start"]).to_numpy(), pd.to_datetime(gt["end"]).to_numpy()
    st = np.array([np.datetime64(pd.Timestamp(i["start"])) for i in incs])
    en = np.array([np.datetime64(pd.Timestamp(i["end"])) for i in incs])
    clean = np.array([not ((gs <= e) & (ge >= s)).any() for s, e in zip(st, en)])
    st = np.sort(st[clean])
    t = win.loc[win["n_events"] > 0, "window_start"].to_numpy()
    if not len(t):
        return None
    t = t[np.random.default_rng(seed).choice(len(t), min(n, len(t)), replace=False)]
    h = np.timedelta64(int(horizon.value), "ns")
    t = t[[not ((x >= gs - h) & (x <= ge + h)).any() for x in t]]
    if not len(t):
        return None
    a = np.searchsorted(st, t - h)
    b = np.searchsorted(st, t - np.timedelta64(int(step.value), "ns"), side="right")
    return round(100 * float(np.mean(b > a)), 1)


def warning_summary(warn: list[dict], n_incidents: int, chance_pct: float | None = None) -> dict:
    if not n_incidents:
        return {}
    pre = [w for w in warn if w["type"] == "precursor"]
    pre_pct = round(100 * len(pre) / n_incidents, 1)
    beats = None if chance_pct is None else bool(pre_pct > 1.5 * chance_pct)
    return {"verdict": ("no precursor alerts" if not pre else
                        "precursor alerts beat chance" if beats else
                        "precursor alerts are NOT better than chance: do not present them as early warnings"),
            "chance_pct": chance_pct, "precursor_vs_chance": None if not chance_pct else round(pre_pct / chance_pct, 2),
            **{"incidents": int(n_incidents), "warned": len(warn), "warned_pct": round(100 * len(warn) / n_incidents, 1),
            "precursor": len(pre), "precursor_pct": round(100 * len(pre) / n_incidents, 1),
            "earlier_failure": len(warn) - len(pre),
            "median_lead_min": round(float(np.median([w["lead_min"] for w in warn])), 1) if warn else None,
            "median_lead_min_precursor": round(float(np.median([w["lead_min"] for w in pre])), 1) if pre else None,
            "high_severity_precursors": sum(w["severity"] == "High" for w in pre)}}
