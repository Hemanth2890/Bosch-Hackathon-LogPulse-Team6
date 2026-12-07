"""Shared log schema: the one format every system's logs are converted into.

Every agent after ingestion reads these columns and nothing else, so five people can
work in parallel against a fixed contract. A field a system does not have stays null;
never change the schema to fit one dataset.
"""
from __future__ import annotations

import pyarrow as pa

LEVELS = ["INFO", "WARN", "ERROR", "FATAL"]
SEVERITY = {lvl: i for i, lvl in enumerate(LEVELS)}  # INFO=0 ... FATAL=3

LOG_SCHEMA = pa.schema([
    ("line_id", pa.int64()),          # 1-based line number in the source file(s)
    ("timestamp", pa.timestamp("ms")),  # naive, as written in the log (sources have no TZ)
    ("system", pa.string()),          # bgl | openstack | linux | android | openssh | proxifier
    ("service", pa.string()),         # coarse service: nova-api, KERNEL, sshd ...
    ("component", pa.string()),       # finer subsystem: nova.compute.manager, ActivityManager ...
    ("entity", pa.string()),          # what you group by: node / instance / request / IP / pid
    ("entity_group", pa.string()),    # coarser entity grouping (e.g. BGL rack-midplane), optional
    ("level", pa.string()),           # INFO | WARN | ERROR | FATAL (normalised)
    ("native_level", pa.string()),    # level exactly as the source wrote it
    ("severity", pa.int8()),          # 0..3, from `level`
    ("template_id", pa.int32()),      # Drain3 cluster id (per system)
    ("template", pa.string()),        # message with variables masked
    ("params", pa.list_(pa.string())),  # extracted variable values
    ("latency_ms", pa.float32()),     # response time if the line has one
    ("label", pa.int8()),             # 1 anomaly, 0 normal, null = unknown
    ("label_source", pa.string()),    # gold (dataset ground truth) | silver (curated rules) | none
    ("alert_type", pa.string()),      # ground-truth alert category when the dataset has one
    ("content", pa.string()),         # message part of the line
    ("raw", pa.string()),             # original line, quoted as evidence
])

COLUMNS = [f.name for f in LOG_SCHEMA]

# Derived per-window metrics table (one row per window x scope).
METRIC_COLUMNS = [
    "window_start", "system", "scope", "scope_value",
    "log_count", "warn_count", "error_count", "error_rate",
    "unique_templates", "new_templates", "unique_entities",
    "p50_latency_ms", "p95_latency_ms", "max_latency_ms",
    "label_count",
]
