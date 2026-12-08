"""Run an Agent through its adapter and publish the dashboard data contract.

    python -m integration.publish                       (both datasets, default Agent)
    python -m integration.publish openstack
    python -m integration.publish bgl --agent log_analysis

Writes data/published/<dataset>/ (see integration/contract.py). These files are small and are
committed, so the hosted dashboard needs no backend and no access to the full logs.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integration import adapters  # noqa: E402
from integration.contract import CONTRACT_VERSION, WINDOW_OPTIONAL, WINDOW_OPTIONAL_PREFIXES, WINDOW_REQUIRED, AgentRun, validate  # noqa: E402

PUBLISHED = ROOT / "data" / "published"
CONTEXT = 10  # lines before and after each evidence event, in time order
EVENT_COLS = ["event_id", "dataset", "ts", "service", "component", "host", "rack", "midplane", "level",
              "level_raw", "severity", "template_id", "template", "message", "raw", "entity_id", "trace_id",
              "latency_ms", "status_code", "duration_s", "duration_kind", "label", "label_src", "label_type",
              "source_file", "line_no"]


def context_ids(order: pd.Series, evidence: set[str], n: int = CONTEXT) -> list[str]:
    """event_ids of the evidence events and n neighbours on each side, by time order."""
    pos = np.flatnonzero(order.isin(evidence).to_numpy())
    if not len(pos):
        return []
    keep = np.unique(np.clip((pos[:, None] + np.arange(-n, n + 1)).ravel(), 0, len(order) - 1))
    return order.iloc[keep].tolist()


def write(run: AgentRun, out: Path) -> dict:
    validate(run)
    out.mkdir(parents=True, exist_ok=True)
    run.anomalies.to_parquet(out / "anomalies.parquet", index=False, compression="zstd")
    cols = WINDOW_REQUIRED + [c for c in WINDOW_OPTIONAL if c in run.windows]
    cols += [c for c in run.windows.columns if c.startswith(WINDOW_OPTIONAL_PREFIXES) and c not in cols]
    run.windows[cols].to_parquet(out / "windows.parquet", index=False, compression="zstd")
    if run.ground_truth is not None:
        run.ground_truth.to_parquet(out / "ground_truth.parquet", index=False, compression="zstd")
    elif (out / "ground_truth.parquet").exists():
        (out / "ground_truth.parquet").unlink()
    for name, table in (("early_warnings", run.early_warnings), ("entities", run.entities)):
        if table is not None:
            table.to_parquet(out / f"{name}.parquet", index=False, compression="zstd")
        elif (out / f"{name}.parquet").exists():
            (out / f"{name}.parquet").unlink()   # never leave a previous Agent's table behind

    evidence = {e for ids in run.anomalies["evidence_event_ids"] for e in json.loads(ids)}
    ev = pd.read_parquet(run.events_file, columns=EVENT_COLS,
                         filters=[("event_id", "in", context_ids(run.event_order, evidence))])
    ev = ev.sort_values(["ts", "event_id"], kind="stable")
    ev["is_evidence"] = ev["event_id"].isin(evidence)
    missing = evidence - set(ev["event_id"])
    if missing:
        raise ValueError(f"{len(missing)} evidence event ids are not in {run.events_file}")
    ev.to_parquet(out / "events.parquet", index=False, compression="zstd")

    (out / "summary.json").write_text(json.dumps(run.summary, indent=2, default=str), encoding="utf-8")
    manifest = {
        "contract_version": CONTRACT_VERSION, "dataset": run.dataset, "agent": run.agent,
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_events_file": Path(run.events_file).name, "agent_settings": run.settings,
        "counts": {"anomalies": len(run.anomalies), "windows": len(run.windows),
                   "ground_truth_incidents": 0 if run.ground_truth is None else len(run.ground_truth),
                   "events_published": len(ev), "evidence_events": int(ev["is_evidence"].sum()),
                   "events_total": int(run.summary["events_total"]),
                   "early_warnings": 0 if run.early_warnings is None else len(run.early_warnings),
                   "entities": 0 if run.entities is None else len(run.entities)},
        "events_note": f"Evidence events plus {CONTEXT} lines either side. Not the full log.",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    return manifest


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("datasets", nargs="*", default=["openstack", "bgl"])
    p.add_argument("--agent", default=adapters.DEFAULT, choices=sorted(adapters.ADAPTERS))
    args = p.parse_args(argv)
    adapter = adapters.get(args.agent)
    for ds in args.datasets:
        t0 = time.time()
        m = write(adapter.run(ds), PUBLISHED / ds)
        from integration.publish_agents import publish_agents   # Day 2 agents; events.parquet was just rewritten
        m["agents"] = publish_agents(ds)
        sizes = {f.name: f"{f.stat().st_size / 1024:.0f} KB" for f in sorted((PUBLISHED / ds).iterdir())}
        print(f"{ds}: {m['counts']} in {time.time() - t0:.0f} s\n  {sizes}")


if __name__ == "__main__":
    main()
