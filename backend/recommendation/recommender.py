"""Turns one anomaly (or one predicted-risk episode) into ranked, evidence-backed actions.

For each trigger:
  1. lines    the log lines in its window and scope (EventIndex.slice)
  2. diagnose the playbook rule that explains most of the fault lines; if none, the rule for the
              anomaly's signal (slow VM, latency spike ...); else a generic fallback
  3. context  which nodes / racks / VM, how many, which start-up step was slow (OpenStack)
  4. actions  the rule's actions whose conditions hold (1-2 nodes -> act on the node; many -> shared cause)
  5. numbers  confidence  = how often this diagnosis was a real fault in the past (training period)
                            x share of the fault lines it explains
              urgency     = max(anomaly severity, predicted risk for that scope)
              priority    = urgency x confidence x action weight  -> High / Medium / Low
              recovery    = median duration of past incidents of this category (before the trigger)
  6. context  the RCA incident it belongs to (root cause, location, dependencies to check) and any
              predicted risk that foresaw it are added to the reason. Settings: configs/recommendation.yaml.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from backend.recommendation import playbook as pb
from backend.recommendation.evidence import EventIndex, History, facts, human, json_list, overlaps, slow_phase

DEFAULTS = {"prior_k": 10, "max_confidence": 0.95, "max_actions": 3, "evidence_per_action": 5,
            "severity_weight": {"High": 1.0, "Medium": 0.6, "Low": 0.3}, "prediction_discount": 0.8,
            "priority_levels": {"High": 0.45, "Medium": 0.2}, "benign_factor": 0.2, "signal_rule_share": 0.5}


@dataclass
class Trigger:
    kind: str                     # anomaly | prediction
    id: str
    scope: str
    scope_value: str
    start: pd.Timestamp
    end: pd.Timestamp
    as_of: pd.Timestamp
    severity: str                 # Low | Medium | High (anomaly severity or predicted risk level)
    signal: str
    evidence: list = field(default_factory=list)
    risk_score: float | None = None
    horizon_s: float | None = None
    factors: list = field(default_factory=list)
    incident_id: str | None = None
    rca: dict | None = None        # RCA incident: rca_id, top_cause, location, confidence, check


def anomaly_triggers(anoms: pd.DataFrame, rca: dict | None = None) -> list[Trigger]:
    rca = rca or {}
    out = []
    for a in anoms.itertuples():
        info = rca.get(a.anomaly_id)
        out.append(Trigger("anomaly", a.anomaly_id, a.scope, str(a.scope_value), pd.Timestamp(a.start), pd.Timestamp(a.end),
                           pd.Timestamp(a.end), a.severity, a.signal, json_list(a.evidence_event_ids),
                           incident_id=info["rca_id"] if info else None, rca=info))
    return out


def prediction_triggers(pred: pd.DataFrame | None, dataset: str, lookback: str = "30min") -> list[Trigger]:
    """Consecutive Medium/High predictions for one scope = one episode = one trigger, at the moment the
    risk first crossed Medium, carrying the episode's highest level."""
    if pred is None or not len(pred):
        return []
    rank = {"Low": 0, "Medium": 1, "High": 2}
    out, n = [], 0
    for (scope, value), g in pred.sort_values("as_of").groupby(["scope", "scope_value"], sort=True):
        g = g.reset_index(drop=True)
        hot = g["risk_level"].map(rank).fillna(0) >= 1
        step = g["as_of"].diff().median() if len(g) > 1 else pd.Timedelta(lookback)
        new = hot & (~hot.shift(1, fill_value=False) | (g["as_of"].diff() > 2 * step))
        ep = new.cumsum().where(hot)
        for _, e in g[hot].groupby(ep[hot]):
            n += 1
            first, top = e.iloc[0], e.loc[e["risk_level"].map(rank).idxmax()]
            factors = json_list(first.get("top_factors"))
            out.append(Trigger("prediction", f"{dataset.upper()}-P{n:05d}", scope, str(value),
                               first["as_of"] - pd.Timedelta(lookback), first["as_of"], first["as_of"],
                               top["risk_level"], "predicted_risk", json_list(first.get("evidence_event_ids")),
                               risk_score=float(top["risk_score"]), horizon_s=float(first["horizon_s"]),
                               factors=[f.get("feature", str(f)) if isinstance(f, dict) else str(f) for f in factors][:3]))
    return out


def train_end(ix: EventIndex, fraction: float = 0.6) -> pd.Timestamp:
    return ix.start + (ix.end - ix.start) * fraction


class Recommender:
    def __init__(self, ix: EventIndex, dataset: str, history: History, predictions: pd.DataFrame | None = None,
                 topology: dict | None = None, settings: dict | None = None):
        self.ix, self.ds, self.hist = ix, dataset, history
        self.s = {**DEFAULTS, **(settings or {})}
        hot = predictions is not None and len(predictions)
        self.pred = predictions[predictions["risk_level"].isin(["Medium", "High"])] if hot else None
        self.topo = topology or {}
        self.precision = {}                                # rule id -> {hits, n}

    # ---------------------------------------------------------------- diagnosis
    def window(self, t: Trigger) -> np.ndarray:
        end = t.end + pd.Timedelta(milliseconds=1) if t.scope == "entity" else t.end
        idx = self.ix.slice(t.start, end, t.scope, t.scope_value)
        if t.scope == "entity" and not len(idx):          # VM lines carry the VM id; fall back to all lines
            idx = self.ix.slice(t.start, end)
        return idx

    def diagnose(self, t: Trigger) -> tuple[pb.Rule, dict]:
        f = facts(self.ix, self.window(t))
        rule = f["rule"]
        sig = pb.signal_rule(self.ds, t.signal)
        # a signal rule (slow VM, latency) is the specific diagnosis when the window's fault lines are only
        # a weak share; it never beats a message rule that explains most fault lines
        if rule is None or (not sig.generic and (f["share"] < self.s["signal_rule_share"] or rule.benign)):
            rule, f["share"], f["by_signal"] = sig, 1.0, True
        return rule, f

    def learn(self, triggers: list[Trigger], incidents: pd.DataFrame | None, cut: pd.Timestamp) -> None:
        """How often each diagnosis was a real (labelled) fault, on anomalies before `cut` only."""
        stats: dict = {}
        if incidents is None or not len(incidents):
            return
        for t in triggers:
            if t.kind != "anomaly" or t.end >= cut:
                continue
            rule, _ = self.diagnose(t)
            s = stats.setdefault(rule.id, [0, 0])
            s[0] += bool(overlaps(t.start, t.end, incidents).any())
            s[1] += 1
        self.precision = {rid: {"hits": h, "n": n} for rid, (h, n) in stats.items()}

    def rule_precision(self, rule: pb.Rule) -> tuple[float, str]:
        s = self.precision.get(rule.id, {"hits": 0, "n": 0})
        k = self.s["prior_k"]
        p = (s["hits"] + k * rule.prior) / (s["n"] + k)
        if rule.benign:
            p = 1 - p if s["n"] else 1 - rule.prior          # confidence that it IS routine
        basis = (f"{s['hits']} of {s['n']} earlier anomalies with this diagnosis were real faults"
                 if s["n"] else "no earlier anomalies with this diagnosis: playbook prior")
        return float(p), basis

    # ---------------------------------------------------------------- urgency
    def prediction_for(self, t: Trigger) -> pd.Series | None:
        """Highest Medium/High prediction for the anomaly's scope (or the whole system) issued within
        its horizon before the anomaly started: the anomaly was foreseen."""
        if self.pred is None or not len(self.pred) or t.kind != "anomaly":
            return None
        p = self.pred
        same = ((p["scope"] == t.scope) & (p["scope_value"] == t.scope_value)) | (p["scope"] == "all")
        before = (p["as_of"] <= t.start) & (p["as_of"] + pd.to_timedelta(p["horizon_s"], unit="s") >= t.start)
        hit = p[same & before]
        return None if hit.empty else hit.loc[hit["risk_score"].idxmax()]

    def urgency(self, t: Trigger) -> tuple[float, str]:
        w = self.s["severity_weight"]
        u, note = w.get(t.severity, 0.3), ""
        pred = self.prediction_for(t)
        if pred is not None and w[pred["risk_level"]] > u:
            u = w[pred["risk_level"]]
            note = f" Predicted {pred['risk_level']} risk ({pred['risk_score']:.2f}) at {str(pred['as_of'])[:19]}."
        if t.kind == "prediction":
            u *= self.s["prediction_discount"]               # not happening yet
        return u, note

    def level(self, score: float) -> str:
        lv = self.s["priority_levels"]
        return "High" if score >= lv["High"] else "Medium" if score >= lv["Medium"] else "Low"

    # ---------------------------------------------------------------- recommendation
    def target(self, rule: pb.Rule, t: Trigger, f: dict) -> str:
        if rule.target:
            return rule.target
        loc = (t.rca or {}).get("location") or ""
        if rule.generic and loc and not loc.startswith("spread"):   # no specific rule: act where RCA pins it
            return loc.split(" ", 1)[-1]
        if self.ds == "openstack":
            host = (self.topo.get("nova-compute") or ["the compute host"])[0]
            return f"{host} (VM {t.scope_value[:8]})" if t.scope == "entity" else host
        if f.get("n_nodes", 0) and f["n_nodes"] <= 2:
            return f["top_node"]
        if f.get("midplanes", "-") != "-":
            return f["midplanes"]
        return t.scope_value if t.scope != "all" else "whole system"

    def recommend(self, t: Trigger) -> list[dict]:
        rule, f = self.diagnose(t)
        ctx = dict(f, target=self.target(rule, t, f), factors=", ".join(t.factors) or "the model's features")
        ctx.setdefault("phase", "unknown")
        phase_note, evidence = "", list(f["evidence"])
        if t.scope == "entity" and rule.id == "os.slow_spawn" and len(self.ix.phases):
            sp = slow_phase(self.ix.phases, t.scope_value, t.start)
            ctx.update({k: v for k, v in sp.items() if k in ("phase", "phase_s", "typical_s")})
            if sp.get("values"):
                phase_note = " Start-up steps: " + ", ".join(f"{p} {v:.1f}s (typical {typ:.1f}s)"
                                                             for p, (v, typ) in sp["values"].items()) + f" [{sp['basis']}]."
                evidence = sp["evidence"]
        if f.get("by_signal") or not evidence:
            evidence = list(t.evidence) or evidence      # the detector's own lines prove a signal anomaly
        evidence = [e for e in dict.fromkeys(evidence)][: self.s["evidence_per_action"]]
        if not evidence:
            return []                                     # nothing to cite: no recommendation

        prec, prec_basis = self.rule_precision(rule)
        share = 0.5 if rule.generic else f["share"]
        conf = float(np.clip(prec * share, 0.01, self.s["max_confidence"]))
        urg, pred_note = self.urgency(t)
        rec = self.hist.recovery(rule.category, t.as_of)
        if "median" in rec:
            rec_s = rec["median"]
            rec_basis = (f"median of {rec['n']} past {rule.category} incidents "
                         f"(middle half {human(rec['p25'])} to {human(rec['p75'])})")
        else:
            rec_s, rec_basis = float(rule.recovery_s), f"playbook estimate (only {rec['n']} past incidents of this kind)"

        if f.get("by_signal") or rule.generic:
            why = f"{rule.title}: detector signal '{t.signal}' ({t.severity})."
        else:
            why = (f"{rule.title}: {f['n_rule_lines']} of {f['n_fault_lines']} fault lines in the window "
                   f"({f['share']:.0%}), on {f['n_nodes']} node(s) [{f['nodes']}], first at {f['first_seen']}.")
        if f["alternatives"]:
            why += " Also seen: " + ", ".join(f"{c} {s:.0%}" for c, s in f["alternatives"]) + "."
        if f["n_benign_lines"]:
            why += f" Ignored {f['n_benign_lines']} routine line(s)."
        if rule.generic and f.get("services"):
            deps = [d for s in f["services"] for d in self.topo.get(f"deps:{s}", [])]
            if deps:
                why += f" Per topology {f['services'][0]} depends on {', '.join(dict.fromkeys(deps))}."
        if t.kind == "prediction":
            why = (f"Predicted {t.severity} risk ({t.risk_score:.2f}) of an incident within "
                   f"{human(t.horizon_s)} for {t.scope_value}. " + why)
        if t.rca:
            r = t.rca
            why += (f" RCA {r['rca_id']} ({r.get('confidence')} confidence, {r.get('evidence_strength')} evidence): "
                    f"most likely root cause {r.get('top_cause') or '?'}" + (f" at {r['location']}" if r.get("location") else "")
                    + (f"; also check {', '.join(r['check'])}" if r.get("check") else "") + ".")
        why += phase_note + pred_note + f" Confidence {conf:.2f}: {prec_basis}"
        why += "." if rule.generic else f"; diagnosis explains {share:.0%} of the fault lines."

        acts = [a for a in rule.actions if a.applies(ctx)][: self.s["max_actions"]]
        rows = []
        for rank, a in enumerate(acts, 1):
            score = round(urg * conf * a.weight * (self.s["benign_factor"] if rule.benign else 1.0), 4)
            rows.append({
                "rec_id": f"{t.id}-R{rank}", "dataset": self.ds, "source_kind": t.kind, "source_id": t.id,
                "incident_id": t.incident_id, "scope": t.scope, "scope_value": t.scope_value, "as_of": t.as_of,
                "rank": rank, "category": rule.category,
                "action_type": "prevent" if t.kind == "prediction" and a.type == "diagnose" else a.type,
                "action": pb.fill(a.text, ctx), "target": ctx["target"], "approval_required": a.type in pb.NEEDS_APPROVAL,
                "priority": "Low" if rule.benign else self.level(score), "priority_score": score,
                "confidence": round(conf, 3), "expected_impact": pb.fill(a.impact, ctx),
                "expected_recovery_s": rec_s, "recovery_basis": rec_basis, "reason": why,
                "invalidated_if": rule.invalidated_if, "evidence_event_ids": json.dumps(evidence)})
        return rows
