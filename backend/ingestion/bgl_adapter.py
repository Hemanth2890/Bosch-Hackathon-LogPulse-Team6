"""BGL (Loghub) adapter -> common events table (schema.py). Streams in chunks, so the full
4.7M-line log fits in memory.

Usage:
    python -m backend.ingestion.bgl_adapter <BGL.log> [out.parquet]

Line: <Label> <Epoch> <Date> <Node> <Time> <NodeRepeat> <Type> <Component> <Level> <Content>
  - 316 lines miss Node/NodeRepeat: the optional group handles them.
  - ts  = epoch -> UTC (Date/Time are US Pacific, never used)
  - label 1 if Label != "-", label_src "line", label_type = alert code
  - host = Node (null if -, NULL, UNKNOWN_LOCATION); rack R30, midplane R30-M0
  - Drain3 two passes: learn templates, then write final templates (ids BGL-<n>)
"""
import re
import sys
from array import array
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

from backend.config import schema

DATASET = "bgl"
CHUNK = 200_000
LINE_RX = (r"^(?P<label>\S+) (?P<epoch>\d+) (?P<date>\S+) (?P<node>\S+) (?P<time>\S+) "
           r"(?:(?P<node_repeat>\S+) )?(?P<type>RAS|NULL) (?P<component>\S+) (?P<level>\S+) ?(?P<msg>.*)$")
NULL_HOSTS = {"-", "NULL", "UNKNOWN_LOCATION", ""}


def miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.masking_instructions = [
        MaskingInstruction(r"0x[0-9a-fA-F]+", "HEX"),
        MaskingInstruction(r"\b[0-9a-fA-F]{8,}\b", "HEX"),
        MaskingInstruction(r"(\d{1,3}\.){3}\d{1,3}(:\d+)?", "IP"),
        MaskingInstruction(r"(/[\w.-]+)+", "PATH"),
        MaskingInstruction(r"\b\d+(\.\d+)?\b", "NUM"),
    ]
    cfg.drain_sim_th = 0.5
    cfg.profiling_enabled = False
    return TemplateMiner(config=cfg)


def chunks(path: Path):
    buf = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh, 1):
            line = line.rstrip("\r\n")
            if line.strip():
                buf.append((i, line))
            if len(buf) >= CHUNK:
                yield buf
                buf = []
    if buf:
        yield buf


def parse(chunk) -> pd.DataFrame:
    raw = pd.Series([l for _, l in chunk], dtype=object)
    df = raw.str.extract(LINE_RX)
    df["raw"], df["line_no"] = raw.values, [i for i, _ in chunk]
    return df[df["msg"].notna()].reset_index(drop=True)   # unparseable lines are skipped (counted)


def build(df: pd.DataFrame, source: str, tids, final) -> pd.DataFrame:
    host = df["node"].where(~df["node"].isin(NULL_HOSTS))
    lv = schema.map_level(df["level"])
    ev = pd.DataFrame({
        "event_id": DATASET + ":" + Path(source).stem + ":" + df["line_no"].astype(str),
        "dataset": DATASET,
        "ts": pd.to_datetime(pd.to_numeric(df["epoch"]), unit="s"),
        "service": df["component"], "component": None, "host": host,
        "rack": host.str.extract(r"^(R\d+)", expand=False), "midplane": host.str.extract(r"^(R\d+-M\d)", expand=False),
        "level": lv["level"].values, "level_raw": df["level"], "severity": lv["severity"].values,
        "template_id": [f"BGL-{t}" for t in tids], "template": [final[t] for t in tids],
        "message": df["msg"], "raw": df["raw"],
        "label": (df["label"] != "-").astype("int8"), "label_src": "line",
        "label_type": df["label"].where(df["label"] != "-"),
        "source_file": Path(source).name, "line_no": df["line_no"],
    })
    return ev


def run(log_path: Path, out_path: Path) -> dict:
    m = miner()
    cids = array("l")
    for c in chunks(log_path):                       # pass 1: learn templates
        cids.extend(m.add_log_message(x)["cluster_id"] for x in parse(c)["msg"])
    final = {cl.cluster_id: cl.get_template() for cl in m.drain.clusters}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = pq.ParquetWriter(out_path, schema.arrow_schema("events"), compression="zstd")
    pos, n_lines, n_events = 0, 0, 0
    try:
        for c in chunks(log_path):                   # pass 2: build + validate + write
            n_lines += len(c)
            df = parse(c)
            ev = schema.conform(build(df, log_path.name, cids[pos:pos + len(df)], final), "events")
            pos += len(df)
            schema.validate(ev, "events")
            writer.write_table(pa.Table.from_pandas(ev, schema=schema.arrow_schema("events"), preserve_index=False))
            n_events += len(ev)
    finally:
        writer.close()
    return {"lines": n_lines, "events": n_events, "skipped": n_lines - n_events, "templates": len(final)}


if __name__ == "__main__":
    src = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else src.with_name("events_bgl.parquet")
    print(run(src, out), "->", out)
