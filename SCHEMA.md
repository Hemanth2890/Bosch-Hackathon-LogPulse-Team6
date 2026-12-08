# LogPulse common schema (v1)

`schema.py` is the source of truth. Every adapter ends with:

```python
from schema import map_level, write
write(df, "events", out_dir / "events.parquet")   # adds missing optional cols, casts, validates
```

Storage: Parquet for tables, JSON for API/agent outputs. Never rename a column outside `schema.py`.

## Tables and who writes them

| Table | One row per | Written by | Read by |
|---|---|---|---|
| `events` | log event | dataset adapters (P1, P2) | everyone |
| `windows` | dataset × scope × time window | features (P3) | detection, prediction, UI |
| `entities` | VM / block / node lifecycle | adapters or features | detection, prediction |
| `incidents` | ground-truth incident from labels | data lead (P5) | evaluation |
| `anomalies` | detected anomaly with evidence | detection (P4) | correlation, advisor, UI |
| `predictions` | risk forecast at a point in time | prediction (Day 2) | recommendation, advisor, UI |

## events

Required: `event_id, dataset, ts, service, level, level_raw, severity, template_id, template, message, raw, source_file, line_no`. Everything else is nullable.

| Column | BGL | OpenStack |
|---|---|---|
| `event_id` | `bgl:<file stem>:<line_no>` | `openstack:<file stem>:<line_no>` |
| `ts` | epoch `Timestamp` → UTC (never `Time-`/`Date`, they are US Pacific) | date + time as recorded (no zone in logs) |
| `service` | `Component` (KERNEL, APP, MMCS, ...) | nova-api / nova-compute / nova-scheduler |
| `component` | hardware unit from `Node`: compute_node, io_node, node_card, link_card, service_card, midplane, rack, control_system (`backend/ingestion/bgl_add_component.py`) | logger name, e.g. `nova.compute.manager` |
| `host` | `Node`; null if empty or `UNKNOWN_LOCATION` | null |
| `rack`, `midplane` | from `Node` (R30, R30-M0) | null |
| `level`, `severity` | `map_level(Level)`: SEVERE → ERROR/3, FATAL → FATAL/4 | `map_level(level)`: WARNING → WARN/1, CRITICAL → FATAL/4 |
| `level_raw` | `Level` as is | level as is |
| `template_id`, `template` | Drain3, ids `BGL-<n>` | Drain3, ids `OS-<n>` |
| `message` / `raw` | `Content` / whole original line | message (tracebacks merged) / original line(s) |
| `entity_id` | null | VM instance UUID |   
| `trace_id` | null | `req-...` id |
| `latency_ms`, `status_code` | null | API `time:` × 1000, HTTP status |
| `duration_s`, `duration_kind` | null | "Took X seconds to spawn/build/..." |
| `label` | 1 if `Label` ≠ `-`, else 0 | 1 if VM in `anomaly_labels.txt`; 0 normal files; null if unknown |
| `label_src` | `line` | `file` / `instance` / `unknown` |
| `label_type` | alert code (KERNDTLB, ...) | `injected_vm_anomaly` |

Rules:
- `level`/`severity` describe the log, **not** whether it is anomalous. Ground truth is only `label`.
- `label = null` means "we don't know", never "normal". Metrics must skip nulls.
- Unknown raw levels map to INFO; add them to `LEVEL_MAP` in `schema.py` instead.

## windows / entities

- Keep empty windows (`n_events = 0`); gaps are signals and models need a regular time grid.
- `scope`: `all`, `service`, `host`, `rack`, `entity`; `scope_value` is the value, `ALL` for `all`.
- Window size per dataset is set in config after looking at the full data, not the 2k sample.
- Models may add numeric feature columns named `f_*` (e.g. `f_spawn_s`, `f_error_rate_ewma`). Any other new column must be added to `schema.py` first.
- `label` in windows = 1 if any event in it has label 1; null if no event is labeled.

## anomalies / predictions

- `evidence_event_ids` is a JSON list of `event_id`s; every anomaly and prediction must cite real events.
- `severity` / `risk_level`: Low | Medium | High.
- `predictions.as_of`: only data up to this time may be used (no leakage).
