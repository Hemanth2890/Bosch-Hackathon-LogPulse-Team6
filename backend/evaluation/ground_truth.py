"""Ground truth -> `incidents` table (schema.py), built from labels only.
  line labels (BGL)        labelled events closer than `gap` form one incident
  instance labels (OS)     one incident per anomalous VM"""
import json

import pandas as pd


def _lst(s: pd.Series, cap: int = 50) -> str:
    v = [str(x) for x in pd.unique(s.dropna())]
    return json.dumps(v[:cap] + (["..."] if len(v) > cap else []))


def build(df: pd.DataFrame, dataset: str, gap: str = "30min") -> pd.DataFrame:
    pos = df[df["_pos"]].sort_values("ts")
    if pos.empty:
        return pd.DataFrame()
    by_instance = pos["entity_id"].notna().all() and dataset == "openstack"
    gid = pos["entity_id"].astype(str) if by_instance else (pos["ts"].diff() > pd.Timedelta(gap)).cumsum()
    rows = []
    for n, (_, g) in enumerate(pos.groupby(gid, sort=False), 1):
        rows.append({"incident_id": f"{dataset.upper()}-GT-{n:04d}", "dataset": dataset,
                     "start": g["ts"].min(), "end": g["ts"].max(), "services": _lst(g["service"]),
                     "hosts": _lst(g["host"]), "entity_ids": _lst(g["entity_id"]),
                     "label_type": str(g["label_type"].dropna().mode().iat[0]) if g["label_type"].notna().any() else None,
                     "n_events": len(g)})
    return pd.DataFrame(rows).sort_values("start").reset_index(drop=True)
