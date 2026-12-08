"""Past-only signals for ranking root causes.

history  How often a service turned out to be the real culprit in EARLIER confirmed failures, i.e.
         labelled failures that ended (plus `history_settle`) before this incident started. Labels are used
         here only as past history, the way an operator remembers which part usually breaks; an incident never
         sees its own label or a later one. With no confirmed past failure, every service gets 0.5 (no effect).
         Laplace-smoothed: (times it was the culprit + 1) / (times it was a candidate + 2).
burst    How unusual a service's ERROR/FATAL lines in the incident are against its own last `burst_window`
         (no labels): rate_now / (rate_now + burst_ratio x rate_before). A service that logs errors all day
         (BGL: DISCOVERY, MMCS, HARDWARE) scores low; one that suddenly starts erroring scores near 1.
"""
from __future__ import annotations

import json

import pandas as pd

from backend.correlation.grouping import span


def _labelled_services(gt: pd.DataFrame, start, end, tol: pd.Timedelta) -> set[str] | None:
    if gt is None or gt.empty or "services" not in gt:
        return None
    gs, ge = pd.to_datetime(gt["start"]), pd.to_datetime(gt["end"])
    hit = gt[(gs <= end + tol) & (ge >= start - tol)]
    out: set[str] = set()
    for v in hit["services"]:
        try:
            out |= {s for s in json.loads(v) if s != "..."} if isinstance(v, str) else set()
        except ValueError:
            pass
    return out or None


class History:
    """Feed incidents in start order with add(); prior(start) only counts incidents settled before `start`."""

    def __init__(self, gt: pd.DataFrame, s: dict):
        self.gt = gt if gt is not None else pd.DataFrame()
        self.tol = pd.Timedelta(s.get("gt_tolerance", "15min"))
        self.settle = pd.Timedelta(s.get("history_settle", "1h"))
        self.done: list[tuple[pd.Timestamp, list[str], set[str]]] = []   # (known_at, candidates, culprits)

    def prior(self, start) -> dict[str, tuple[int, int]]:
        """{service: (times it was the culprit, times it was a candidate)} over settled past failures."""
        counts: dict[str, list[int]] = {}
        for known_at, cands, culprits in self.done:
            if known_at <= start:
                for c in cands:
                    k = counts.setdefault(c, [0, 0])
                    k[0] += c in culprits
                    k[1] += 1
        return {c: (h, n) for c, (h, n) in counts.items()}

    def add(self, inc: dict) -> None:
        culprits = _labelled_services(self.gt, inc["start"], inc["end"], self.tol)
        if culprits and inc["root_causes"]:
            self.done.append((pd.Timestamp(inc["end"]) + self.tol + self.settle,
                              [c["component"] for c in inc["root_causes"]], culprits))


def history_score(prior: dict | None, c: str) -> float:
    h, n = (prior or {}).get(c, (0, 0))
    return round((h + 1) / (n + 2), 3)


def burst_scores(ab: pd.DataFrame, ev: pd.DataFrame, start, end, s: dict) -> dict[str, float]:
    """{service: 0..1} from ERROR/FATAL line rates inside the incident vs the window before it."""
    if ab.empty or ev is None or ev.empty:
        return {}
    win = pd.Timedelta(s.get("burst_window", "24h"))
    ratio = float(s.get("burst_ratio", 10))
    minutes = max((pd.Timestamp(end) - pd.Timestamp(start)) / pd.Timedelta("1min"), 1.0)
    before = span(ev, pd.Timestamp(start) - win, start)
    before = before[before["severity"] >= 2]["service"].astype(str).value_counts()
    now = ab[ab["severity"] >= 2]["service"].astype(str).value_counts()
    out = {}
    for c in ab["service"].astype(str).unique():
        r_now = now.get(c, 0) / minutes
        r_before = before.get(c, 0) / (win / pd.Timedelta("1min"))
        out[c] = round(float(r_now / (r_now + ratio * r_before)) if r_now > 0 else 0.0, 3)
    return out

