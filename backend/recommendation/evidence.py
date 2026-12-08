"""Fast access to the log lines behind an anomaly, and the history the agent learns from.

EventIndex   events sorted by time; slice(start, end, scope, value) -> row positions in O(log n).
             Every distinct message is matched against the playbook once (BGL: 4.7M lines).
facts()      what the lines in a window say: which fault rule explains them, which nodes / racks, evidence ids.
vm_phases()  OpenStack: seconds each VM spent in claim / image / boot, to say WHICH start-up step was slow.
History      past incidents (labels) -> recovery times and how often each diagnosis was a real fault.
             Only data from before the moment a recommendation is made is used.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from backend.recommendation import playbook as pb

COLS = ["event_id", "ts", "service", "host", "rack", "midplane", "severity", "message", "entity_id"]
CAT = ["service", "host", "rack", "midplane", "message", "entity_id"]
VM_MARKERS = {"claim_start": "Attempting claim", "claim_end": "Claim successful", "image_start": "Creating image",
              "vm_started": "VM Started", "spawned": "Instance spawned successfully"}


def _codes(s: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    c = s.astype("category")
    return c.cat.codes.to_numpy(np.int32), np.asarray(c.cat.categories.astype(str), dtype=object)


class EventIndex:
    def __init__(self, df: pd.DataFrame, dataset: str):
        df = df.sort_values("ts", kind="stable").reset_index(drop=True)
        self.ds = dataset
        self.rules = pb.rules_for(dataset)
        self.ts = df["ts"].to_numpy("datetime64[ns]")
        self.event_id = df["event_id"].astype(str).to_numpy(object)
        self.severity = df["severity"].fillna(0).to_numpy(np.int8)
        self.codes, self.values = {}, {}
        for c in CAT:
            if c in df.columns and df[c].notna().any():
                self.codes[c], self.values[c] = _codes(df[c])
        self.msg = self.codes["message"]
        self.rule_of_msg = pb.match_messages(self.values["message"], dataset)
        self.rule = np.where(self.msg >= 0, self.rule_of_msg[np.maximum(self.msg, 0)], -1)
        self.phases = vm_phases(self) if dataset == "openstack" and "entity_id" in self.codes else pd.DataFrame()

    @classmethod
    def load(cls, dataset: str, path) -> "EventIndex":
        have = set(pq.read_schema(path).names)
        cols = [c for c in COLS if c in have]
        t = pq.read_table(path, columns=cols, read_dictionary=[c for c in CAT if c in cols])
        return cls(t.to_pandas(), dataset)

    @property
    def start(self):
        return pd.Timestamp(self.ts[0])

    @property
    def end(self):
        return pd.Timestamp(self.ts[-1])

    def slice(self, start, end, scope: str = "all", value: str = "ALL") -> np.ndarray:
        """Positions of events with start <= ts < end in the given scope."""
        lo = np.searchsorted(self.ts, np.datetime64(pd.Timestamp(start), "ns"), "left")
        hi = np.searchsorted(self.ts, np.datetime64(pd.Timestamp(end), "ns"), "left")
        idx = np.arange(lo, hi)
        col = {"service": "service", "host": "host", "rack": "rack", "midplane": "midplane", "entity": "entity_id"}.get(scope)
        if col and col in self.codes:
            vals = self.values[col]
            code = np.flatnonzero(vals == str(value))
            idx = idx[self.codes[col][idx] == code[0]] if len(code) else idx[:0]
        return idx

    def top(self, col: str, idx: np.ndarray, k: int = 5) -> list[str]:
        if col not in self.codes or not len(idx):
            return []
        c = self.codes[col][idx]
        c = c[c >= 0]
        if not len(c):
            return []
        u, n = np.unique(c, return_counts=True)
        return [str(self.values[col][u[i]]) for i in np.argsort(-n, kind="stable")[:k]]

    def n_distinct(self, col: str, idx: np.ndarray) -> int:
        if col not in self.codes or not len(idx):
            return 0
        c = self.codes[col][idx]
        return int(len(np.unique(c[c >= 0])))


def _short(items: list[str], n_total: int, k: int = 3) -> str:
    if not items:
        return "-"
    s = ", ".join(items[:k])
    return s + (f" (+{n_total - k} more)" if n_total > k else "")


def facts(ix: EventIndex, idx: np.ndarray, k_ev: int = 5) -> dict:
    """Which playbook rule explains the lines in a window, and the context to fill its actions.

    fault lines   = lines a non-benign rule matches, plus ERROR/FATAL lines no rule matches
    share         = fault lines of the winning rule / all fault lines (how dominant the diagnosis is)
    """
    rule = ix.rule[idx]
    benign = np.array([r.benign for r in ix.rules] + [False])           # index -1 -> False
    is_benign = benign[rule]
    fault = (rule >= 0) & ~is_benign
    unmatched_alert = (rule < 0) & (ix.severity[idx] >= 2)
    n_fault = int(fault.sum() + unmatched_alert.sum())
    out = {"n_lines": int(len(idx)), "n_fault_lines": n_fault, "n_benign_lines": int(is_benign.sum()),
           "rule": None, "share": 0.0, "alternatives": []}
    if fault.any():
        r, n = np.unique(rule[fault], return_counts=True)
        order = np.argsort(-n, kind="stable")
        best = int(r[order[0]])
        out.update(rule=ix.rules[best], share=float(n[order[0]] / n_fault))
        out["alternatives"] = [(ix.rules[int(r[i])].category, round(float(n[i] / n_fault), 2)) for i in order[1:3]]
        sel = idx[rule == best]
    elif is_benign.any() and not unmatched_alert.any():
        r = int(np.bincount(rule[is_benign]).argmax())
        out.update(rule=ix.rules[r], share=1.0)
        sel = idx[rule == r]
    else:
        sel = idx[ix.severity[idx] >= 2] if unmatched_alert.any() else idx
    n_nodes = ix.n_distinct("host", sel)
    nodes, racks, mids = ix.top("host", sel), ix.top("rack", sel), ix.top("midplane", sel)
    out.update(
        evidence=[ix.event_id[i] for i in sel[:k_ev]],
        first_seen=str(pd.Timestamp(ix.ts[sel[0]]))[:19] if len(sel) else "-",
        n_nodes=n_nodes, top_node=nodes[0] if nodes else "-", node_list=nodes,
        nodes=_short(nodes, n_nodes), racks=_short(racks, ix.n_distinct("rack", sel)),
        midplanes=_short(mids, ix.n_distinct("midplane", sel)), services=ix.top("service", sel, 3),
        n_rule_lines=int(len(sel)))
    return out


def vm_phases(ix: EventIndex) -> pd.DataFrame:
    """Per VM: seconds in claim / image creation / boot, from its own start-up marker lines."""
    ent = ix.codes["entity_id"]
    msgs = ix.values["message"].astype(str)
    first = {}
    for name, text in VM_MARKERS.items():
        hit = np.char.find(msgs.astype("U"), text) >= 0
        sel = np.flatnonzero(hit[ix.msg] & (ent >= 0))
        if not len(sel):
            return pd.DataFrame()
        first[name] = pd.DataFrame({"e": ent[sel], "i": sel}).groupby("e")["i"].min()
    t = pd.DataFrame(first).dropna().astype(int)
    sec = lambda a, b: (ix.ts[t[b].to_numpy()] - ix.ts[t[a].to_numpy()]) / np.timedelta64(1, "s")
    out = pd.DataFrame({"claim": sec("claim_start", "claim_end"), "image": sec("image_start", "vm_started"),
                        "boot": sec("vm_started", "spawned"), "first_ts": ix.ts[t["claim_start"].to_numpy()]},
                       index=[ix.values["entity_id"][e] for e in t.index])
    for name in ("image_start", "vm_started", "spawned"):
        out[f"{name}_id"] = ix.event_id[t[name].to_numpy()]
    return out.sort_values("first_ts")


def slow_phase(phases: pd.DataFrame, vm: str, before, min_history: int = 20) -> dict:
    """Which start-up step was slow for this VM, against typical VMs that started BEFORE it."""
    if phases.empty or vm not in phases.index:
        return {"phase": "unknown"}
    row = phases.loc[vm]
    past = phases[(phases["first_ts"] < np.datetime64(pd.Timestamp(before), "ns")) & (phases.index != vm)]
    basis = f"median of {len(past)} earlier VMs"
    if len(past) < min_history:
        past, basis = phases.drop(index=vm), f"median of the {len(phases) - 1} other VMs (too few earlier ones)"
    best, best_excess, vals = "unknown", 0.0, {}
    for p in ("claim", "image", "boot"):
        v, typ = float(row[p]), float(past[p].median())
        vals[p] = (v, typ)
        if v - typ > max(best_excess, 2.0) and v > 1.5 * typ:
            best, best_excess = p, v - typ
    out = {"phase": best, "basis": basis, "values": vals,
           "evidence": [row["image_start_id"], row["vm_started_id"], row["spawned_id"]]}
    if best != "unknown":
        out["phase_s"], out["typical_s"] = f"{vals[best][0]:.1f}", f"{vals[best][1]:.1f}"
    return out


def overlaps(start, end, inc: pd.DataFrame) -> np.ndarray:
    return ((inc["start"] <= pd.Timestamp(end)) & (inc["end"] >= pd.Timestamp(start))).to_numpy()


class History:
    """Labelled incidents (schema `incidents`) -> recovery times per category, past only.
    Incident duration (first to last labelled line) is the proxy for time to recover."""

    def __init__(self, incidents: pd.DataFrame | None, dataset: str, min_n: int = 3):
        self.min_n = min_n
        if incidents is None or not len(incidents):
            self.inc = pd.DataFrame(columns=["start", "end", "category", "dur"])
            return
        cat = pb.category_of_label(dataset)
        inc = incidents.copy()
        inc["category"] = inc["label_type"].map(cat)
        inc["dur"] = (inc["end"] - inc["start"]).dt.total_seconds()
        self.inc = inc.sort_values("end")

    def recovery(self, category: str | None, as_of) -> dict:
        past = self.inc[self.inc["end"] < pd.Timestamp(as_of)]
        if category is not None:
            past = past[past["category"] == category]
        d = past["dur"].to_numpy(float)
        if len(d) < self.min_n:
            return {"n": len(d)}
        return {"n": len(d), "median": float(np.median(d)), "p25": float(np.percentile(d, 25)),
                "p75": float(np.percentile(d, 75))}


def human(s) -> str:
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return "unknown"
    s = float(s)
    if s < 60:
        return "under 1 min"
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.0f} min" if s < 5400 else f"{s / 3600:.1f} h"


def json_list(s) -> list:
    if isinstance(s, str) and s:
        try:
            v = json.loads(s)
            return v if isinstance(v, list) else []
        except ValueError:
            return []
    return []
