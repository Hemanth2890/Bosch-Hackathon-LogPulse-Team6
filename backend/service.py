"""LogPulse API: the live replay and the Advisor, for the web dashboard (nginx proxies /api/ here).

    uvicorn backend.service:app --port 8000            docs at http://localhost:8000/docs

GET  /api/health                       is the service up, is an LLM key set
GET  /api/presets                      demo windows per dataset
POST /api/replay                       {dataset, preset} or {dataset, start, end} -> {run_id}; runs in the background
GET  /api/replay/{run_id}              progress (orchestrator audit trail per step) and, when done, the result
GET  /api/replay/{run_id}/lines        replayed log lines of the window, in time order (?offset=&limit=)
POST /api/ask                          {question, dataset, run_id?} -> Advisor answer + the evidence bundle
GET  /api/explain/{dataset}/{item_id}  evidence bundle for one incident / anomaly / action (?run_id=)

One replay runs at a time (each agent loads its slice into memory); a second request gets HTTP 409.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from backend.advisor.agent import Advisor, settings
from backend.live.replay import LIVE, PRESETS, new_run
from backend.orchestration.evidence import Plan, Source, gather

ROOT = Path(__file__).resolve().parents[1]
KEEP_RUNS = 12
STEP_NAMES = {"replay": "Replay logs", "log_analysis": "Log Analysis", "correlation": "Correlation",
              "prediction": "Prediction", "recommendation": "Recommendation", "context": "Combine evidence"}

app = FastAPI(title="LogPulse API")
_lock = threading.Lock()
_running: dict[str, subprocess.Popen] = {}
_advisor: Advisor | None = None


def advisor() -> Advisor:
    global _advisor
    if _advisor is None:
        _advisor = Advisor()
    return _advisor


def _run_dir(run_id: str) -> Path:
    d = (LIVE / run_id).resolve()
    if d.parent != LIVE.resolve() or not (d / "meta.json").exists():
        raise HTTPException(404, f"no replay {run_id}")
    return d


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _prune() -> None:
    runs = sorted((p for p in LIVE.glob("*") if p.is_dir()), key=lambda p: p.stat().st_mtime)
    for p in runs[:-KEEP_RUNS]:
        if p.name not in _running:
            shutil.rmtree(p, ignore_errors=True)


@app.get("/api/health")
def health():
    s = settings()
    key = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    return {"ok": True, "llm": key, "model": s.get("model") if key else None,
            "replay_running": any(p.poll() is None for p in _running.values())}


@app.get("/api/presets")
def presets():
    return {"presets": PRESETS}


class ReplayReq(BaseModel):
    dataset: str
    preset: str | None = None
    start: str | None = None
    end: str | None = None


@app.post("/api/replay")
def start_replay(body: ReplayReq):
    if body.dataset not in PRESETS:
        raise HTTPException(400, f"unknown dataset {body.dataset}")
    if body.preset:
        p = next((x for x in PRESETS[body.dataset] if x["id"] == body.preset), None)
        if p is None:
            raise HTTPException(400, f"unknown preset {body.preset}")
        start, end = p["start"], p["end"]
    elif body.start and body.end:
        start, end = body.start, body.end
    else:
        raise HTTPException(400, "give a preset, or start and end")
    with _lock:
        for rid, proc in list(_running.items()):
            if proc.poll() is None:
                raise HTTPException(409, f"replay {rid} is still running")
            _running.pop(rid)
        try:
            d = new_run(body.dataset, start, end, body.preset)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        env = {**os.environ, "LOGPULSE_OUT": str(d), "LOGPULSE_EVENTS": str(d / "events.parquet"),
               "PYTHONWARNINGS": "ignore"}
        log = open(d / "replay.log", "w", encoding="utf-8")
        _running[d.name] = subprocess.Popen([sys.executable, "-m", "backend.live.replay", str(d)], cwd=ROOT, env=env,
                                            stdout=log, stderr=subprocess.STDOUT)
        _prune()
    return {"run_id": d.name}


@app.get("/api/replay/{run_id}")
def replay_status(run_id: str):
    d = _run_dir(run_id)
    meta = _read(d / "meta.json", {})
    prog = _read(d / "progress.json", {}) or {}
    audit = _read(d / meta["dataset"] / "orchestrator_run.json", {}) or {}
    done = {s["id"]: s for s in audit.get("steps", [])}
    current = prog.get("stage")
    steps = []
    rep = prog.get("replay")
    steps.append({"id": "replay", "name": STEP_NAMES["replay"],
                  "status": "ok" if rep else ("running" if current == "replay" else "waiting"),
                  "seconds": (rep or {}).get("seconds"),
                  "headline": f"{rep['lines_in_window']:,} log lines in the window" if rep else None})
    for sid in ("log_analysis", "correlation", "prediction", "recommendation", "context"):
        rec = done.get(sid)
        if rec:
            res = (audit.get("results") or {}).get(sid) or {}
            steps.append({"id": sid, "name": STEP_NAMES[sid], "status": rec["status"], "seconds": rec.get("seconds"),
                          "headline": rec.get("headline") or res.get("headline"), "note": rec.get("note"),
                          "problems": rec.get("problems"), "errors": [e["error"] for e in rec.get("errors", [])],
                          "definition_of_done": rec.get("definition_of_done")})
        else:
            steps.append({"id": sid, "name": STEP_NAMES[sid],
                          "status": "running" if current == sid and prog.get("status") == "running" else "waiting"})
    heads = _read(d / "headlines.json", {}) or {}
    for s in steps:
        s["headline"] = s.get("headline") or heads.get(s["id"])
    proc = _running.get(run_id)
    alive = proc is not None and proc.poll() is None
    out = {"meta": meta, "status": prog.get("status", "queued") if alive or prog.get("status") != "running" else "failed",
           "stage": current, "seconds": prog.get("seconds"), "error": prog.get("error"), "steps": steps,
           "orchestrator": {"engine": audit.get("engine"), "status": audit.get("status"),
                            "definition_of_done": audit.get("definition_of_done")}}
    if prog.get("stage") == "done":
        out["result"] = _read(d / "result.json")
    return out


@app.get("/api/replay/{run_id}/lines")
def replay_lines(run_id: str, offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=1000)):
    d = _run_dir(run_id)
    meta = _read(d / "meta.json", {})
    p = d / "events.parquet"
    prog = _read(d / "progress.json", {})
    if not p.exists() or "replay" not in prog:               # slice still being written
        return {"total": 0, "lines": [], "pending": prog.get("stage") not in ("error",)}
    cache = d / "window_lines.parquet"
    if not cache.exists():
        ev = pd.read_parquet(p, columns=["event_id", "ts", "level", "service", "host", "message"],
                             filters=[("ts", ">=", pd.Timestamp(meta["start"]))])
        ev.sort_values(["ts", "event_id"]).reset_index(drop=True).to_parquet(cache)
    ev = pd.read_parquet(cache)
    part = ev.iloc[offset:offset + limit]
    return {"total": len(ev), "offset": offset,
            "lines": [{**r, "ts": str(r["ts"])[:19], "message": str(r["message"])[:220]} for r in part.to_dict("records")]}


class AskReq(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    dataset: str = "bgl"
    run_id: str | None = None


@app.post("/api/ask")
def ask(body: AskReq):
    run_dir = _run_dir(body.run_id) if body.run_id else None
    return advisor().ask(body.question, body.dataset, run_dir)


@app.get("/api/explain/{dataset}/{item_id}")
def explain(dataset: str, item_id: str, run_id: str | None = None):
    src = Source.replay(_run_dir(run_id), dataset) if run_id else Source.published(dataset)
    return gather(src, Plan(dataset=dataset, intent="explain", item_id=item_id))
