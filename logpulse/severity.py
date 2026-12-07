"""Severity classification: the core of LogPulse.

Two layers
----------
1. Event severity (ML). Every log line from every system is classified onto ONE scale:
       0 INFO      normal operation
       1 WARN      degraded / suspicious, no failure yet
       2 ERROR     an operation failed
       3 CRITICAL  component/node failure or alert that needs action now
   Systems disagree wildly on levels (BGL marks 347 of 2,000 lines FATAL but only 143 are
   real alerts; Linux, OpenSSH and Proxifier have no levels at all), so the raw level is
   not a usable severity. The classifier learns severity from the message text and
   context instead of trusting the level field.

   Training targets
     * gold (BGL): a labelled alert -> CRITICAL; any other line -> its level, capped at
       ERROR. This teaches the model that most "FATAL" lines are noise.
     * weak (all other systems): normalised native level combined with curated per-system
       rules (configs/datasets.yaml). The model distils these into a text classifier that
       also scores lines no rule covers.
   Features: TF-IDF over words and character n-grams of `component + template`, plus
   template rarity. The level field is NOT a feature, so the model works on systems with
   no levels.

   Honest evaluation
     * grouped CV by template: the model is always scored on templates it never saw
       (no memorising "template 17 = ERROR").
     * leave-one-system-out: train on 5 systems, classify the 6th.
     * BGL gold: CRITICAL vs the native FATAL baseline.

2. Incident severity (SEV1..SEV4). Each detected incident gets a transparent points score
   (max event severity, real alerts, blast radius, detector agreement, novelty, duration,
   latency) with a written breakdown of why, downgraded when the spike is recurring/expected.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import FeatureUnion

SEV_CLASSES = ["INFO", "WARN", "ERROR", "CRITICAL"]


# --------------------------------------------------------------------------- data prep
def severity_targets(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Returns (target 0..3, source 'gold'|'weak') per line."""
    if (df["label_source"] == "gold").any():
        gold = df["label_source"] == "gold"
        tgt = np.where(gold & (df["label"] == 1), 3,
                       np.where(gold, np.minimum(df["severity"], 2), df["severity"]))
        src = np.where(gold, "gold", "weak")
    else:
        tgt, src = df["severity"].to_numpy(), np.full(len(df), "weak")
    return pd.Series(tgt, index=df.index, dtype=int), pd.Series(src, index=df.index)


def _text(system: pd.Series, component: pd.Series, template: pd.Series) -> pd.Series:
    return (component.fillna("").astype(str) + " " + template.fillna("").astype(str)
            .str.replace(r"<(\*|[A-Z]+)>", " ", regex=True))


SEED_PATH = Path(__file__).resolve().parents[1] / "configs" / "severity_seed.yaml"


def seed_rows(path: Path = SEED_PATH) -> pd.DataFrame:
    """Generic ops-knowledge examples (configs/severity_seed.yaml), source 'seed'."""
    import yaml
    if not path.exists():
        return pd.DataFrame()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    recs = []
    for cls, msgs in raw.items():
        for msg in msgs:
            recs.append({"system": "seed", "component": "", "template_id": -(len(recs) + 1),
                         "template": msg, "target": SEV_CLASSES.index(cls), "source": "seed",
                         "count": 3, "rarity": 0.8})
    return pd.DataFrame(recs)


def build_table(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per (system, component, template, target) with its line count."""
    rows = []
    for sys_key, df in frames.items():
        tgt, src = severity_targets(df)
        freq = df["template_id"].map(df["template_id"].value_counts()) / len(df)
        t = pd.DataFrame({
            "system": sys_key, "component": df["component"].astype(str), "template_id": df["template_id"],
            "template": df["template"], "target": tgt, "source": src,
            "rarity": (-np.log(freq) / np.log(max(len(df), 2))).clip(0, 1),
        })
        g = (t.groupby(["system", "component", "template_id", "template", "target", "source"], dropna=False)
             .agg(count=("rarity", "size"), rarity=("rarity", "first")).reset_index())
        # One row per template, labelled with its MAJORITY severity. Lines whose severity
        # depends on a masked variable (status 200 vs 404 share one template) are handled
        # at prediction time by the per-line rule floor, not by the template model.
        keys = ["system", "component", "template_id", "template", "source"]
        tot = g.groupby(keys, dropna=False)["count"].transform("sum")
        g = (g.sort_values("count", ascending=False).drop_duplicates(keys)
             .assign(count=lambda d: tot.loc[d.index]))
        rows.append(g)
    rows.append(seed_rows())
    tab = pd.concat(rows, ignore_index=True)
    tab["text"] = _text(tab["system"], tab["component"], tab["template"])
    tab["group"] = tab["system"] + ":" + tab["template_id"].astype(str)
    tab["weight"] = np.log1p(tab["count"]) * tab["source"].map({"gold": 3.0, "seed": 2.0}).fillna(1.0)
    return tab


# --------------------------------------------------------------------------- model
@dataclass
class SeverityModel:
    vec: FeatureUnion
    clf: LogisticRegression

    @staticmethod
    def _features():
        return FeatureUnion([
            ("word", TfidfVectorizer(lowercase=True, token_pattern=r"[A-Za-z][A-Za-z_]+",
                                     ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
            ("char", TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(3, 5),
                                     sublinear_tf=True, min_df=2, max_features=30000)),
        ])

    @classmethod
    def fit(cls, tab: pd.DataFrame) -> "SeverityModel":
        vec = cls._features()
        X = hstack([vec.fit_transform(tab["text"]), csr_matrix(tab[["rarity"]].to_numpy())]).tocsr()
        clf = LogisticRegression(max_iter=3000, C=4.0, class_weight="balanced")
        clf.fit(X, tab["target"], sample_weight=tab["weight"])
        return cls(vec, clf)

    def _X(self, text: pd.Series, rarity: pd.Series):
        return hstack([self.vec.transform(text), csr_matrix(np.asarray(rarity, float).reshape(-1, 1))]).tocsr()

    def predict_proba(self, text: pd.Series, rarity: pd.Series) -> np.ndarray:
        """Probabilities over all 4 classes (classes missing in training get 0)."""
        p = self.clf.predict_proba(self._X(text, rarity))
        full = np.zeros((p.shape[0], 4))
        full[:, self.clf.classes_.astype(int)] = p
        return full

    def explain(self, text: str, rarity: float = 0.5, top: int = 6) -> dict:
        """Top features pushing this message towards its predicted class."""
        X = self._X(pd.Series([text]), pd.Series([rarity]))
        proba = self.predict_proba(pd.Series([text]), pd.Series([rarity]))[0]
        k = int(proba.argmax())
        ci = list(self.clf.classes_.astype(int)).index(k)
        names = list(self.vec.get_feature_names_out()) + ["template_rarity"]
        contrib = X.multiply(self.clf.coef_[ci]).toarray()[0]
        idx = np.argsort(-contrib)[:top]
        feats = [{"feature": names[i].split("__", 1)[-1], "weight": round(float(contrib[i]), 3)}
                 for i in idx if contrib[i] > 0]
        return {"severity": SEV_CLASSES[k], "confidence": round(float(proba[k]), 3),
                "probabilities": dict(zip(SEV_CLASSES, np.round(proba, 3).tolist())), "drivers": feats}

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @staticmethod
    def load(path: Path) -> "SeverityModel":
        return joblib.load(path)


# --------------------------------------------------------------------------- evaluation
def _report(y, p, w) -> dict:
    labels = [0, 1, 2, 3]
    present = sorted(set(np.asarray(y).tolist()) | set(np.asarray(p).tolist()))
    rep = classification_report(y, p, labels=labels, target_names=SEV_CLASSES, sample_weight=w,
                                output_dict=True, zero_division=0)
    return {
        "macro_f1": round(float(f1_score(y, p, labels=present, average="macro", sample_weight=w, zero_division=0)), 3),
        "weighted_f1": round(float(f1_score(y, p, labels=present, average="weighted", sample_weight=w, zero_division=0)), 3),
        "accuracy": round(float(np.average(np.asarray(y) == np.asarray(p), weights=w)), 3),
        "per_class": {c: {k: round(float(v), 3) for k, v in rep[c].items()} for c in SEV_CLASSES},
        "confusion_matrix": confusion_matrix(y, p, labels=labels, sample_weight=w).astype(int).tolist(),
    }


def evaluate_model(tab: pd.DataFrame, n_splits: int = 5) -> tuple[dict, pd.DataFrame]:
    """Returns (metrics, out-of-fold predictions per non-seed table row).

    Seed (generic knowledge) rows are always in training and never scored. The returned
    frame carries `oof_pred` / `oof_expected` so downstream evaluation (e.g. line-level
    anomaly AP on BGL) never uses a model that saw the row's own label."""
    out: dict = {}
    seeds = tab[tab["source"] == "seed"]
    tab = tab[tab["source"] != "seed"].reset_index(drop=True)
    proba = np.zeros((len(tab), 4))
    gkf = GroupKFold(n_splits=min(n_splits, tab["group"].nunique()))
    for tr, te in gkf.split(tab, tab["target"], tab["group"]):
        m = SeverityModel.fit(pd.concat([tab.iloc[tr], seeds]))
        proba[te] = m.predict_proba(tab["text"].iloc[te], tab["rarity"].iloc[te])
    oof = proba.argmax(1)
    w = tab["count"].to_numpy()
    out["unseen_template_cv"] = _report(tab["target"], oof, w)
    out["unseen_template_cv"]["per_system"] = {
        s: _report(tab.loc[i, "target"], oof[i], w[i])["macro_f1"]
        for s, i in tab.groupby("system").groups.items()}

    # leave one system out
    loso = {}
    for s in tab["system"].unique():
        te = tab["system"] == s
        if te.all() or tab.loc[~te, "target"].nunique() < 2:
            continue
        m = SeverityModel.fit(pd.concat([tab[~te], seeds]))
        p = m.predict_proba(tab.loc[te, "text"], tab.loc[te, "rarity"]).argmax(1)
        r = _report(tab.loc[te, "target"], p, w[te.to_numpy()])
        loso[s] = {"macro_f1": r["macro_f1"], "accuracy": r["accuracy"]}
    out["leave_one_system_out"] = loso

    # BGL gold: CRITICAL vs real alert labels, against the native-FATAL baseline
    gold = tab["source"] == "gold"
    if gold.any():
        y = (tab.loc[gold, "target"] == 3).to_numpy()
        p = oof[gold.to_numpy()] == 3
        pr, rc, f1, _ = precision_recall_fscore_support(y, p, average="binary", sample_weight=w[gold.to_numpy()], zero_division=0)
        out["gold_critical"] = {"precision": round(float(pr), 3), "recall": round(float(rc), 3), "f1": round(float(f1), 3),
                                "note": "out-of-fold, unseen templates; compare with the native-level baseline"}
    oof_tab = tab[["system", "component", "template_id", "target"]].copy()
    oof_tab["oof_pred"] = oof
    oof_tab["oof_expected"] = (proba * np.arange(4)).sum(1) / 3
    return out, oof_tab


def native_baseline_bgl(df: pd.DataFrame) -> dict | None:
    if not (df["label_source"] == "gold").any():
        return None
    y = df["label"] == 1
    p = df["native_level"].isin(["FATAL", "FAILURE"])
    pr, rc, f1, _ = precision_recall_fscore_support(y, p, average="binary", zero_division=0)
    return {"precision": round(float(pr), 3), "recall": round(float(rc), 3), "f1": round(float(f1), 3),
            "fatal_lines": int(p.sum()), "real_alerts": int(y.sum()), "fatal_but_normal": int((p & ~y).sum())}


def rule_floor(df: pd.DataFrame, rules: list | None) -> np.ndarray:
    """Per-line minimum severity from the profile's explicit rules (-1 = no rule matched).
    Rules look at the actual line (e.g. 'status: 404'), which the template model cannot see."""
    floor = np.full(len(df), -1, dtype=np.int8)
    content = df["content"].fillna("").astype(str)
    for pattern, level in rules or []:
        m = (floor < 0) & content.str.contains(pattern, regex=True).to_numpy()
        floor[m] = {"INFO": 0, "WARN": 1, "ERROR": 2, "FATAL": 3, "CRITICAL": 3}[level]
    return floor


def apply_model(model: SeverityModel, df: pd.DataFrame, rules: list | None = None) -> pd.DataFrame:
    """Adds sev_pred (0..3), sev_class, sev_conf, sev_expected (0..1) to the log frame.
    Final class = max(template classifier, per-line rule floor)."""
    freq = df["template_id"].map(df["template_id"].value_counts()) / len(df)
    rarity = (-np.log(freq) / np.log(max(len(df), 2))).clip(0, 1)
    uniq = pd.DataFrame({"component": df["component"].astype(str), "template": df["template"], "rarity": rarity})
    key = uniq.drop_duplicates()
    proba = model.predict_proba(_text(None, key["component"], key["template"]), key["rarity"])
    key = key.assign(sev_pred=proba.argmax(1), sev_conf=proba.max(1),
                     sev_expected=(proba * np.arange(4)).sum(1) / 3)
    out = uniq.merge(key, on=["component", "template", "rarity"], how="left")
    df = df.copy()
    floor = rule_floor(df, rules)
    pred = out["sev_pred"].astype(np.int8).to_numpy()
    df["sev_model"] = pred
    df["sev_pred"] = np.maximum(pred, floor).astype(np.int8)
    df["sev_by_rule"] = floor > pred
    df["sev_class"] = pd.Series(df["sev_pred"]).map(dict(enumerate(SEV_CLASSES))).to_numpy()
    df["sev_conf"] = np.where(df["sev_by_rule"], 1.0, out["sev_conf"]).astype("float32")
    df["sev_expected"] = np.maximum(out["sev_expected"].to_numpy(), np.clip(floor, 0, 3) / 3).astype("float32")
    return df


# --------------------------------------------------------------------------- incidents
SEV_LEVELS = ["SEV1", "SEV2", "SEV3", "SEV4"]
SEV_MEANING = {"SEV1": "Critical - act now", "SEV2": "High - act within the hour",
               "SEV3": "Medium - investigate today", "SEV4": "Low - monitor"}


def incident_severity(inc: dict, lines: pd.DataFrame) -> dict:
    pts, why = 0, []
    if len(lines):
        max_sev = int(lines["sev_pred"].max())
        n_crit = int((lines["sev_pred"] == 3).sum())
        n_err = int((lines["sev_pred"] == 2).sum())
    else:
        max_sev, n_crit, n_err = 0, 0, 0
    base = {3: 4, 2: 2, 1: 1, 0: 0}[max_sev]
    pts += base
    why.append(f"+{base} highest event severity {SEV_CLASSES[max_sev]} ({n_crit} critical, {n_err} error lines)")
    # NOTE: ground-truth labels are deliberately NOT used here: at runtime there are none.
    if n_crit >= 10:
        pts += 1
        why.append(f"+1 {n_crit} critical events in one incident")
    n_ent_total = int(lines["entity"].nunique()) if len(lines) else 0
    n_svc = int(lines["service"].nunique()) if len(lines) else 0
    if n_ent_total >= 20 or n_svc >= 3:
        pts += 2
        why.append(f"+2 wide blast radius ({n_ent_total} entities, {n_svc} services)")
    elif n_ent_total >= 5 or n_svc >= 2:
        pts += 1
        why.append(f"+1 several entities/services affected ({n_ent_total} entities, {n_svc} services)")
    v = inc.get("votes", 1)
    if v >= 2:
        pts += v - 1
        why.append(f"+{v - 1} {v} independent detectors agree")
    if inc.get("novel_templates"):
        pts += 1
        why.append("+1 never-seen-before message type")
    if inc.get("windows", 1) >= 3:
        pts += 1
        why.append(f"+1 sustained over {inc['windows']} windows")
    lat, base_lat = inc.get("p95_latency_ms"), inc.get("baseline_p95_latency_ms")
    if lat and base_lat and lat > 2 * base_lat:
        pts += 1
        why.append(f"+1 p95 latency {lat:.0f} ms vs baseline {base_lat:.0f} ms")
    if inc.get("recurring"):
        pts -= 3
        why.append("-3 recurring at the same hour on several days (expected, e.g. scheduled job)")
    sev = "SEV1" if pts >= 8 else "SEV2" if pts >= 5 else "SEV3" if pts >= 3 else "SEV4"
    return {"severity": sev, "severity_meaning": SEV_MEANING[sev], "severity_points": int(pts),
            "severity_breakdown": why}
