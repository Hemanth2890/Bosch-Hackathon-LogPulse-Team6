"""events -> `entities` table (schema.py): one row per entity_id (VM instance, ...).

f_ features: f_lifetime_s, f_<kind>_s per duration_kind (spawn, build, destroy, ...),
f_image_to_start_s ("Creating image" -> "VM Started"), and robust z-scores f_<kind>_z.
Reproduces the team's entities.parquet (which had no generating code).
"""
import json

import numpy as np
import pandas as pd


def robust_z(x: pd.Series) -> pd.Series:
    med = x.median()
    mad = (x - med).abs().median() * 1.4826
    return (x - med) / (mad if mad and mad > 0 else (x.std() or 1.0))


def standard_z(x: pd.Series) -> pd.Series:
    """Classic z-score (x - mean) / std across all entities."""
    return (x - x.mean()) / (x.std() or 1.0)


def build_entities(df: pd.DataFrame, dataset: str, entity_type: str = "instance") -> pd.DataFrame:
    d = df[df["entity_id"].notna()].sort_values(["entity_id", "ts"], kind="stable")
    if d.empty:
        return pd.DataFrame()
    g = d.groupby("entity_id", observed=True)
    lab = d["label"].astype("float")
    ent = pd.DataFrame({
        "first_ts": g["ts"].min(), "last_ts": g["ts"].max(), "n_events": g.size(),
        "n_error": g["_err"].sum(), "n_templates": g["template_id"].nunique(),
        "template_seq": g["template_id"].agg(lambda s: json.dumps([str(x) for x in s])),
        "label": lab.groupby(d["entity_id"]).max(),
        "label_type": d.groupby("entity_id")["label_type"].first() if "label_type" in d else None,
    })
    ent["f_lifetime_s"] = (ent["last_ts"] - ent["first_ts"]).dt.total_seconds()
    dur = d.dropna(subset=["duration_s"])
    if len(dur):
        piv = dur.pivot_table(index="entity_id", columns="duration_kind", values="duration_s", aggfunc="max", observed=True)
        for k in piv.columns:
            ent[f"f_{k}_s"] = piv[k]
    tpl = d["template"].astype(str)
    a = d[tpl.str.contains("Creating image", regex=False)].groupby("entity_id")["ts"].min()
    b = d[tpl.str.contains("VM Started", regex=False)].groupby("entity_id")["ts"].min()
    if len(a) and len(b):
        ent["f_image_to_start_s"] = (b - a).dt.total_seconds()
    for c in [c for c in ent.columns if c.startswith("f_") and c.endswith("_s") and c != "f_lifetime_s"]:
        if ent[c].notna().sum() >= 20:
            ent[c[:-2] + "_z"] = robust_z(ent[c])          # robust: median / MAD (used to flag)
            ent[c[:-2] + "_zstd"] = standard_z(ent[c])    # standard: mean / std (reported)
    ent = ent.reset_index()
    ent["dataset"], ent["entity_type"] = dataset, entity_type
    return ent
