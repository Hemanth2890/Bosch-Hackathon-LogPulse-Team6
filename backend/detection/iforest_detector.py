"""Isolation Forest on window features (lightweight: 100 trees x 256 samples, trains in seconds
even on 62k BGL windows). Catches unusual MIXES of events where no single metric spikes.
Partial windows (f_coverage < min_coverage) are scored but never flagged: their low counts
are an artefact of the file boundary, not behaviour."""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler


def detect(win: pd.DataFrame, tmat: pd.DataFrame, trees: int = 100, max_samples: int = 256,
           contamination: float = 0.02, seed: int = 42, min_coverage: float = 0.5) -> pd.DataFrame:
    out = pd.DataFrame(index=win.index)
    if len(win) < 20:
        out["if_flag"], out["if_score"] = False, 0.0
        return out
    extra = pd.DataFrame({"n_events": np.log1p(win["n_events"]), "error_rate": win["error_rate"],
                          "n_warn": np.log1p(win["n_warn"]), "n_fatal": np.log1p(win["n_fatal"]),
                          "n_new_templates": win["n_new_templates"]})
    if win["latency_p95_ms"].notna().any():
        extra["latency_p95_ms"] = win["latency_p95_ms"].fillna(win["latency_p95_ms"].median())
    X = np.hstack([np.log1p(tmat.to_numpy(float)), extra.to_numpy(float)])
    X = np.nan_to_num(StandardScaler().fit_transform(X))
    model = IsolationForest(n_estimators=trees, max_samples=min(max_samples, len(X)),
                            contamination=contamination, random_state=seed, n_jobs=-1).fit(X)
    s = -model.score_samples(X)
    out["if_score"] = (s - s.min()) / (s.max() - s.min() + 1e-12)
    out["if_flag"] = model.predict(X) == -1
    if "f_coverage" in win:
        out["if_flag"] &= (win["f_coverage"] >= min_coverage).to_numpy()
    return out
