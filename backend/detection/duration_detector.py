"""Entity lifecycle-duration detector (code for what anomalies_vm.csv held).

OpenStack's injected anomalies log no errors at all; the only signal is a VM spawning
2-2.5x slower. Flags entities whose robust z of a duration is >= threshold."""
import pandas as pd


def detect(ent: pd.DataFrame, events: pd.DataFrame, z_threshold: float = 5.0) -> list[dict]:
    zcols = [c for c in ent.columns if c.startswith("f_") and c.endswith("_z") and not c.endswith("_zstd")]
    if not zcols:
        return []
    main = "f_spawn_z" if "f_spawn_z" in zcols else zcols[0]
    kind = main[2:-2]
    norm = ent[f"f_{kind}_s"].median()
    mean, std = ent[f"f_{kind}_s"].mean(), ent[f"f_{kind}_s"].std()
    hits = ent[ent[main] >= z_threshold].sort_values(main, ascending=False)
    eid = events["entity_id"].astype(object)
    out = []
    for r in hits.itertuples():
        val = getattr(r, f"f_{kind}_s")
        zstd = (val - mean) / (std or 1.0)
        expl = (f"VM took {val:.1f}s to {kind}: mean={mean:.1f}s, std={std:.2f}s, z={zstd:.1f} "
                f"(median {norm:.1f}s, robust z={getattr(r, main):.0f})")
        if "f_image_to_start_s" in ent and pd.notna(getattr(r, "f_image_to_start_s", None)):
            expl += f"; slow phase: image creation to VM start {r.f_image_to_start_s:.1f}s"
        ev = events[eid == r.entity_id]
        key = ev[ev["duration_kind"].astype(str).eq(kind) | ev["template"].astype(str).str.contains("Creating image|VM Started")]
        out.append({"entity_id": r.entity_id, "kind": kind, "value_s": float(val), "normal_s": float(norm),
                    "z": float(getattr(r, main)), "z_std": float(zstd), "mean_s": float(mean), "std_s": float(std),
                    "start": r.first_ts, "end": r.last_ts, "explanation": expl,
                    "evidence_event_ids": key["event_id"].astype(str).head(6).tolist(),
                    "n_hosts": 1, "n_services": int(ev["service"].nunique()),
                    "label": None if pd.isna(r.label) else int(r.label)})
    return out
