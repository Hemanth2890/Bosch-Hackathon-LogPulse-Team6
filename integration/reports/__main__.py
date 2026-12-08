"""Publish every agent's report for the web frontend (integration/reports/contract.py).

    python -m integration.reports                 both datasets, from data/processed/<ds>/
    python -m integration.reports bgl --tests     also run each agent's pytest files and show the results

Run the agents first (they write data/processed/). This step only reads their outputs, so it takes
seconds and never changes an agent. Output: data/published/index.json and data/published/<ds>/.
"""
from __future__ import annotations

import argparse
import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from integration.reports.common import PROCESSED, PUBLISHED, Ctx, clean, hourly, iso, pick_freq  # noqa: E402
from integration.reports.contract import CONTRACT, empty_report, summarize_tests, validate  # noqa: E402
from integration.reports.registry import AGENTS, DATASETS  # noqa: E402

EVENT_COLS = ["event_id", "ts", "level", "service", "component", "host", "template", "message", "raw"]


def run_unit_tests() -> dict[str, dict]:
    """Run every agent's pytest files once; results per file."""
    files = sorted({f for a in AGENTS for f in a["tests"] if (ROOT / f).exists()})
    if not files:
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "junit.xml"
        subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}", *files],
                       cwd=ROOT, capture_output=True, text=True)
        if not xml.exists():
            return {}
        out: dict[str, dict] = {}
        for tc in ET.parse(xml).getroot().iter("testcase"):
            parts = (tc.get("classname") or "").split(".")      # tests.test_x[.TestClass] -> tests/test_x.py
            f = (tc.get("file") or "/".join(parts[:2]) + ".py").replace("\\", "/")
            outcome = "passed"
            if tc.find("failure") is not None or tc.find("error") is not None:
                outcome = "failed"
            elif tc.find("skipped") is not None:
                outcome = "skipped"
            out.setdefault(f, []).append({"name": tc.get("name"), "outcome": outcome,
                                          "seconds": round(float(tc.get("time") or 0), 2)})
    return out


def unit_summary(agent: dict, results: dict) -> dict | None:
    cases = [c for f in agent["tests"] for c in results.get(f, [])]
    if not cases:
        return None
    n = lambda k: sum(c["outcome"] == k for c in cases)  # noqa: E731
    return {"files": agent["tests"], "passed": n("passed"), "failed": n("failed"), "skipped": n("skipped"),
            "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "cases": cases}


def events_lookup(ds: str, ids: set[str]) -> dict[str, dict]:
    if not ids:
        return {}
    try:
        from backend.config import events_path
        import pyarrow.compute as pc
        import pyarrow.dataset as pads
        path = events_path(ds)
        d = pads.dataset(str(path))
        cols = [c for c in EVENT_COLS if c in d.schema.names]
        t = d.to_table(columns=cols, filter=pc.field("event_id").isin(sorted(ids))).to_pandas()
    except Exception as e:  # missing or LFS-pointer events file: evidence shown as ids only
        print(f"  ! events lookup for {ds} skipped: {e}")
        return {}
    return {r["event_id"]: clean({k: (iso(v) if k == "ts" else v) for k, v in r.items() if k != "event_id"})
            for r in t.to_dict(orient="records")}


def overview(ds: str) -> dict:
    d = PROCESSED / ds
    s = json.loads((d / "summary.json").read_text(encoding="utf-8")) if (d / "summary.json").exists() else {}
    o = s.get("overview", {})
    out = {"dataset": ds, **DATASETS.get(ds, {"name": ds}), "events": o.get("events"), "start": o.get("start"),
           "end": o.get("end"), "templates": o.get("templates"), "window": s.get("window"),
           "levels": o.get("levels"), "services": o.get("services"), "activity": None, "incidents": []}
    if (d / "windows.parquet").exists():
        w = pd.read_parquet(d / "windows.parquet", columns=["scope", "window_start", "n_events", "n_error", "n_warn"])
        w = w[w["scope"] == "all"]
        if len(w):
            freq = pick_freq(w["window_start"].min(), w["window_start"].max())
            out["activity"] = {"freq": freq, "points": hourly(w, freq).to_dict(orient="records")}
    if (d / "incidents.parquet").exists():
        i = pd.read_parquet(d / "incidents.parquet", columns=["incident_id", "start", "end", "label_type"])
        out["incidents"] = [{"id": r.incident_id, "start": iso(r.start), "end": iso(r.end), "type": r.label_type}
                            for r in i.itertuples()]
    return clean(out)


def publish_dataset(ds: str, tests: dict, out_root: Path) -> list[dict]:
    t0 = time.time()
    out = out_root / ds
    shutil.rmtree(out / "agents", ignore_errors=True)
    (out / "agents").mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out / "graphs", ignore_errors=True)          # older layout: one file per graph
    reports, cited_by = [], {}
    graphs: dict[str, dict] = {}
    for a in AGENTS:
        meta = {k: a[k] for k in ("id", "order", "name", "short", "role")}
        if a["adapter"] is None:
            rep = empty_report(meta, ds, "planned")
        else:
            mod = importlib.import_module(a["adapter"])
            ctx = Ctx(ds)
            if not ctx.has(*getattr(mod, "OUTPUTS", ())):
                rep = empty_report(meta, ds, "not_run")
                rep["notes"] = [f"No outputs yet in data/processed/{ds}/ (needs: {', '.join(mod.OUTPUTS)})."]
            else:
                try:
                    body = mod.build(ctx)
                    rep = {**empty_report(meta, ds, "ok"), **body}
                    cited_by[a["id"]] = set(ctx.cited)
                    graphs.update(ctx.graphs)
                except Exception as e:
                    traceback.print_exc()
                    rep = empty_report(meta, ds, "error", f"{type(e).__name__}: {e}")
        rep["unit_tests"] = unit_summary(a, tests)
        rep["playbook"] = playbook(a, Ctx(ds)) if rep["status"] == "ok" else None
        reports.append(rep)

    lookup = events_lookup(ds, set().union(*cited_by.values()) if cited_by else set())
    for rep in reports:
        ids = cited_by.get(rep["id"])
        if ids and lookup:
            missing = len(ids - lookup.keys())
            rep["checks"].append({"name": "Cited log lines found in the events file",
                                  "status": "pass" if missing == 0 else "fail",
                                  "detail": f"{len(ids):,} distinct event_ids cited, {missing} not found"})
        f = rep.get("findings")
        if f and "rows" in f:
            rows = f.pop("rows")
            f["file"] = f"agents/{rep['id']}.findings.json"
            (out / f["file"]).write_text(json.dumps(clean(rows), separators=(",", ":")), encoding="utf-8")
        rep["summary"] = summarize_tests(rep["tests"])
        problems = validate(rep)
        if problems:
            raise ValueError(f"{ds}/{rep['id']} breaks the report contract: {problems}")
        (out / "agents" / f"{rep['id']}.json").write_text(json.dumps(clean(rep), indent=1), encoding="utf-8")
    # one file for all graphs: a handful of files to commit instead of one per incident
    (out / "graphs.json").write_text(json.dumps(clean(graphs), separators=(",", ":")), encoding="utf-8")
    (out / "events.json").write_text(json.dumps(lookup, separators=(",", ":")), encoding="utf-8")
    (out / "overview.json").write_text(json.dumps(overview(ds), separators=(",", ":")), encoding="utf-8")
    line = ", ".join(f"{r['id']}={r['status']}" + (f"({r['summary']['pass']}/{len(r['tests'])} pass)" if r["tests"] else "")
                     for r in reports)
    print(f"== {ds} ({time.time() - t0:.1f} s): {line}; {len(lookup):,} log lines, {len(graphs)} graphs")
    return reports


def playbook(agent: dict, ctx: Ctx) -> dict | None:
    """The agent's own definition-of-done checks (playbooks/*.md), as it wrote them into its report."""
    if not agent.get("playbook"):
        return None
    md, src = agent["playbook"]
    dod = (ctx.json(src, {}) or {}).get("definition_of_done") or {}
    status = {"Pass": "pass", "Fail": "fail", "Unverified": "unverified"}
    checks = [{"name": c.get("check"), "status": status.get(c.get("status"), "unverified"), "detail": c.get("evidence", "")}
              for c in dod.get("checks", [])]
    return {"file": md, "source": src, "checks": checks,
            "summary": {k: sum(c["status"] == k for c in checks) for k in ("pass", "fail", "unverified")}}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("datasets", nargs="*", help="default: every dataset with outputs in data/processed/")
    ap.add_argument("--tests", action="store_true", help="run each agent's pytest files and include the results")
    ap.add_argument("--out", default=str(PUBLISHED))
    args = ap.parse_args(argv)
    out_root = Path(args.out)
    datasets = args.datasets or [d for d in DATASETS if (PROCESSED / d).exists()]
    tests = run_unit_tests() if args.tests else {}
    if args.tests:
        print(f"unit tests: {sum(len(v) for v in tests.values())} cases in {len(tests)} files")
    done = {}
    for ds in datasets:
        done[ds] = publish_dataset(ds, tests, out_root)
    index_path = out_root / "index.json"
    old = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    published = {d["id"]: d for d in old.get("datasets", [])}
    for ds, reps in done.items():
        published[ds] = {"id": ds, **DATASETS.get(ds, {"name": ds}),
                         "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "agents": {r["id"]: {"status": r["status"], **r["summary"],
                                              "playbook": (r.get("playbook") or {}).get("summary")} for r in reps}}
    index = {"contract": CONTRACT, "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "datasets": [published[d] for d in DATASETS if d in published],
             "agents": [{k: a[k] for k in ("id", "order", "name", "short", "role")} for a in sorted(AGENTS, key=lambda a: a["order"])]}
    index_path.write_text(json.dumps(index, indent=1), encoding="utf-8")
    print(f"wrote {index_path}")


if __name__ == "__main__":
    main()
