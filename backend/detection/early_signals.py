"""Early-warning signals with evidence (Milestone 2): what shows up BEFORE failures?

Failure onsets = ground-truth incident starts (labels) or, without labels, ERROR+ events
after a quiet period. For each onset, look back `lookback`:
  template precursors  templates far more common there than in a random slot (lift),
                       with support, median lead time and an example event_id
  metric precursors    window metrics before onsets vs normal windows
Binary search on sorted timestamps -> scales to the full BGL."""
import numpy as np
import pandas as pd

MAX_ONSETS = 3000


def onsets(df: pd.DataFrame, gt: pd.DataFrame, lookback: pd.Timedelta) -> tuple[pd.Series, str]:
    if gt is not None and len(gt):
        s = pd.Series(pd.to_datetime(gt["start"]).sort_values().to_numpy())
        return s[s.diff().isna() | (s.diff() > lookback)].reset_index(drop=True), "ground-truth incidents"
    e = df.loc[df["_err"], "ts"]
    return (e[e.diff().isna() | (e.diff() > lookback)].reset_index(drop=True),
            "ERROR+ events after a quiet period (no ground truth)")


def template_precursors(df: pd.DataFrame, on: pd.Series, lookback: pd.Timedelta, top: int = 10,
                        min_lead_s: float = 60.0) -> list[dict]:
    """Messages seen far more often before failures than at random. Messages that show up only
    seconds before the failure are part of it, not a warning: median lead must be >= min_lead_s."""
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
        if len(leads) < min_sup or lift <= 1.0 or np.median(leads) < min_lead_s:
            continue
        r = df.iloc[first_row[code]]
        rows.append({"template_id": str(uniq[code]), "template": str(r["template"]), "service": str(r["service"]),
                     "support": len(leads), "onsets": n, "precedes_pct": round(100 * len(leads) / n, 1),
                     "baseline_pct": round(100 * b, 1), "lift": round(lift, 2),
                     "median_lead_s": round(float(np.median(leads)), 1), "is_failure_template": bool(fail.get(code, False)),
                     "example_event_id": str(df["event_id"].iloc[ex[code]])})
    rows.sort(key=lambda r: (r["is_failure_template"], -r["lift"] * np.log1p(r["support"])))
    return rows[:top]


EVIDENCE_COL = {"n_fatal": "_fat", "n_error": "_err", "n_warn": "_warn", "f_n_timeout": "_timeout", "f_n_restart": "_restart"}


def precursor_evidence(df: pd.DataFrame, on: pd.Series, col: str, lookback: pd.Timedelta,
                       min_lead_s: float = 60.0, k: int = 3, ids: int = 5) -> list[dict]:
    """For the k failures with the most `col` events in [onset - lookback, onset - min_lead_s],
    list those earlier events: the proof behind 'FATAL is 7x higher before failures'."""
    ts = df["ts"].to_numpy()
    flag = df[col].to_numpy()
    lb, ml = np.timedelta64(int(lookback.value), "ns"), np.timedelta64(int(min_lead_s * 1e9), "ns")
    cands = []
    for t0 in on.to_numpy():
        a, b = np.searchsorted(ts, t0 - lb), np.searchsorted(ts, t0 - ml)
        hits = np.flatnonzero(flag[a:b]) + a
        if len(hits):
            cands.append((len(hits), t0, hits))
    out = []
    for n, t0, hits in sorted(cands, key=lambda c: -c[0])[:k]:
        out.append({"failure_start": str(pd.Timestamp(t0)), "events_before": int(n),
                    "first_lead_min": round(float((t0 - ts[hits[0]]) / np.timedelta64(1, "s")) / 60, 1),
                    "event_ids": df["event_id"].iloc[hits[:ids]].astype(str).tolist()})
    return out


def metric_precursors(win: pd.DataFrame, on: pd.Series, window: str, lookback_windows: int, labelled: bool,
                      df: pd.DataFrame | None = None) -> list[dict]:
    if on.empty:
        return []
    ws = win["window_start"].to_numpy()
    ow = np.searchsorted(ws, on.dt.floor(window).to_numpy())
    onset, pre = np.zeros(len(win), bool), np.zeros(len(win), bool)
    for i in ow:
        if i < len(win):
            onset[i] = True
        pre[max(0, i - lookback_windows):i] = True
    pre &= ~onset
    quiet = (win["f_n_label_pos"] == 0) if labelled else (win["n_error"] == 0)
    normal = ~(pre | onset) & quiet.to_numpy()
    out = []
    for m in ["n_error", "n_fatal", "n_warn", "n_events", "n_new_templates", "f_n_timeout", "f_n_restart", "latency_p95_ms", "n_status_4xx"]:
        if m not in win or win[m].isna().all() or not pre.any() or not normal.any():
            continue
        p, b = win.loc[pre, m].mean(), win.loc[normal, m].mean()
        if pd.isna(p) or pd.isna(b):
            continue
        ratio = p / b if b > 0 else (np.inf if p > 0 else 1.0)
        row = {"metric": m, "pre_failure_mean": round(float(p), 3), "normal_mean": round(float(b), 3),
               "ratio": None if np.isinf(ratio) else round(float(ratio), 2), "elevated": bool(ratio > 1.25)}
        if df is not None and row["elevated"] and m in EVIDENCE_COL:
            row["evidence"] = precursor_evidence(df, on, EVIDENCE_COL[m], pd.Timedelta(window) * lookback_windows)
        out.append(row)
    return sorted(out, key=lambda r: -(r["ratio"] or 1e9))
