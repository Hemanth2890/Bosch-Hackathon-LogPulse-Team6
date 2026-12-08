"""LogPulse common schema (v1). Single source of truth for every table.

Every adapter, detector and model reads/writes these tables. Use:
    from schema import conform, validate
    df = conform(df, "events")   # adds missing optional columns, orders + casts
    validate(df, "events")       # raises ValueError listing every problem

Rules
- Column names are fixed. Add a field here first, then use it.
- Datasets fill what they have; optional columns stay null.
- Models may add numeric feature columns prefixed `f_` to windows/entities.
"""
import pyarrow as pa
import pandas as pd

LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
# raw level -> (level, severity 0-4). Extend when a dataset brings new values.
LEVEL_MAP = {
    "DEBUG": ("DEBUG", 0), "TRACE": ("DEBUG", 0),
    "INFO": ("INFO", 0), "NOTICE": ("INFO", 0),
    "WARN": ("WARN", 1), "WARNING": ("WARN", 1),
    "ERROR": ("ERROR", 2), "ERR": ("ERROR", 2),
    "SEVERE": ("ERROR", 3), "FAILURE": ("FATAL", 4),
    "FATAL": ("FATAL", 4), "CRITICAL": ("FATAL", 4), "PANIC": ("FATAL", 4),
}
LABEL_SRC = ["line", "instance", "block", "file", "unknown"]
RISK_LEVELS = ["Low", "Medium", "High"]
EVIDENCE_STRENGTH = ["errors", "warnings", "phase", "statistical"]
ACTION_TYPES = ["diagnose", "mitigate", "fix", "prevent", "monitor"]
SOURCE_KINDS = ["anomaly", "prediction"]

TS = pa.timestamp("ms")

# (name, type, required)
TABLES = {
    # 1 row per log event
    "events": [
        ("event_id", pa.string(), True),      # "<dataset>:<file stem>:<line_no>", unique, cited as evidence
        ("dataset", pa.string(), True),       # bgl | openstack | hdfs | ...
        ("ts", TS, True),                     # BGL: UTC from epoch; OpenStack: as recorded (no zone in logs)
        ("service", pa.string(), True),       # top-level subsystem: nova-api, KERNEL, APP ...
        ("component", pa.string(), False),    # finer part: logger/module name
        ("host", pa.string(), False),         # machine / node
        ("rack", pa.string(), False),         # location group (BGL rack)
        ("midplane", pa.string(), False),     # location sub-group (BGL midplane)
        ("level", pa.string(), True),         # one of LEVELS
        ("level_raw", pa.string(), True),     # level exactly as in the log
        ("severity", pa.int8(), True),        # 0 info .. 4 fatal (from LEVEL_MAP)
        ("template_id", pa.string(), True),   # "<DS>-<n>", dataset-prefixed
        ("template", pa.string(), True),
        ("message", pa.string(), True),       # message text (tracebacks merged in)
        ("raw", pa.string(), True),           # original line(s), untouched
        ("entity_id", pa.string(), False),    # VM instance / HDFS block / job id
        ("trace_id", pa.string(), False),     # request id linking events across services
        ("latency_ms", pa.float64(), False),  # request response time
        ("status_code", pa.int16(), False),   # HTTP or exit status
        ("duration_s", pa.float64(), False),  # "took X seconds" style values
        ("duration_kind", pa.string(), False),# what duration_s measures (spawn, build, ...)
        ("label", pa.int8(), False),          # 1 anomalous, 0 normal, null unknown
        ("label_src", pa.string(), False),    # what was labeled: one of LABEL_SRC
        ("label_type", pa.string(), False),   # failure category if given (BGL alert code)
        ("source_file", pa.string(), True),
        ("line_no", pa.int64(), True),
    ],
    # 1 row per (dataset, scope, scope_value, window)
    "windows": [
        ("dataset", pa.string(), True),
        ("scope", pa.string(), True),         # all | service | host | rack | entity
        ("scope_value", pa.string(), True),   # "ALL", "nova-api", "R30", ...
        ("window_start", TS, True),
        ("window_end", TS, True),
        ("n_events", pa.int64(), True),       # 0 for empty windows (keep them!)
        ("n_warn", pa.int64(), True),
        ("n_error", pa.int64(), True),        # severity >= 2
        ("n_fatal", pa.int64(), True),
        ("error_rate", pa.float64(), True),   # n_error / n_events, 0 if empty
        ("n_templates", pa.int64(), True),
        ("n_new_templates", pa.int64(), True),# not seen in any earlier window
        ("n_hosts", pa.int64(), False),
        ("n_error_hosts", pa.int64(), False),
        ("latency_p50_ms", pa.float64(), False),
        ("latency_p95_ms", pa.float64(), False),
        ("n_status_4xx", pa.int64(), False),
        ("n_status_5xx", pa.int64(), False),
        ("duration_max_s", pa.float64(), False),
        ("template_counts", pa.string(), True),  # JSON {template_id: count}
        ("n_labeled", pa.int64(), True),      # events with non-null label
        ("label", pa.int8(), False),          # 1 if any event label==1, null if none labeled
    ],
    # 1 row per entity (VM, block, node): lifecycle-level view
    "entities": [
        ("dataset", pa.string(), True),
        ("entity_type", pa.string(), True),   # instance | block | node
        ("entity_id", pa.string(), True),
        ("first_ts", TS, True),
        ("last_ts", TS, True),
        ("n_events", pa.int64(), True),
        ("n_error", pa.int64(), True),
        ("n_templates", pa.int64(), True),
        ("template_seq", pa.string(), True),  # JSON list of template_ids in order
        ("label", pa.int8(), False),
        ("label_type", pa.string(), False),
    ],
    # ground truth, built from labels by the data lead
    "incidents": [
        ("incident_id", pa.string(), True),
        ("dataset", pa.string(), True),
        ("start", TS, True),
        ("end", TS, True),
        ("services", pa.string(), True),      # JSON list
        ("hosts", pa.string(), False),        # JSON list
        ("entity_ids", pa.string(), False),   # JSON list
        ("label_type", pa.string(), False),
        ("n_events", pa.int64(), True),
    ],
    # detector output (Phase 3) -> input to correlation, advisor, UI
    "anomalies": [
        ("anomaly_id", pa.string(), True),
        ("dataset", pa.string(), True),
        ("scope", pa.string(), True),
        ("scope_value", pa.string(), True),
        ("start", TS, True),
        ("end", TS, True),
        ("detector", pa.string(), True),      # robust_z | iforest | rule:<name> | ...
        ("signal", pa.string(), True),        # error_rate | latency | duration | new_template | ...
        ("score", pa.float64(), True),
        ("severity", pa.string(), True),      # Low | Medium | High
        ("is_transient", pa.bool_(), True),   # short spike vs sustained anomaly
        ("evidence_event_ids", pa.string(), True),  # JSON list of event_id
        ("explanation", pa.string(), True),   # one line, human readable
    ],
    # prediction output (Phase 5)
    "predictions": [
        ("dataset", pa.string(), True),
        ("scope", pa.string(), True),
        ("scope_value", pa.string(), True),
        ("as_of", TS, True),                  # only data up to here was used
        ("horizon_s", pa.int64(), True),      # predicting an incident within this horizon
        ("risk_score", pa.float64(), True),   # 0..1
        ("risk_level", pa.string(), True),    # Low | Medium | High
        ("time_to_failure_s", pa.float64(), False),
        ("model", pa.string(), True),
        ("top_factors", pa.string(), True),   # JSON [{feature, value, contribution}]
        ("evidence_event_ids", pa.string(), False),
    ],
    # correlation / root cause (Day 2, Agent 2): 1 row per correlated incident
    "rca": [
        ("rca_id", pa.string(), True),            # "<DS>-C<n>"
        ("dataset", pa.string(), True),
        ("start", TS, True),
        ("end", TS, True),
        ("n_anomalies", pa.int64(), True),
        ("anomaly_ids", pa.string(), True),       # JSON list of anomalies.anomaly_id
        ("severity", pa.string(), True),          # Low | Medium | High (worst anomaly)
        ("services", pa.string(), True),          # JSON {service: abnormal lines}
        ("hosts", pa.string(), False),            # JSON {host: abnormal lines}, top 20
        ("racks", pa.string(), False),            # JSON {rack: abnormal lines}, top 20
        ("entity_ids", pa.string(), False),       # JSON list of VMs / blocks in the incident
        ("timeline", pa.string(), True),          # JSON [{ts, kind, component, where, level, template, event_id}]
        ("root_causes", pa.string(), True),       # JSON ranked [{component, score, factors, location, evidence_event_ids, explanation}]
        ("top_cause", pa.string(), True),         # component of rank 1 ("" if none)
        ("top_cause_location", pa.string(), False),  # e.g. "host R30-M0-N9-C:J16-U01"
        ("top_score", pa.float64(), True),        # 0..1
        ("confidence", pa.string(), True),        # Low | Medium | High (score and margin over rank 2)
        ("evidence_strength", pa.string(), True), # errors | warnings | phase | statistical
        ("suspected_dependencies", pa.string(), False),  # JSON list: dependencies of the top cause with no abnormal lines
        ("evidence_event_ids", pa.string(), True),  # JSON list of event_id, from the top 3 causes
        ("explanation", pa.string(), True),       # one line, human readable
        ("graph_path", pa.string(), False),       # graphs/<rca_id>.json
    ],
    # recommendations (Day 2, Agent 4): 1 row per recommended action
    "recommendations": [
        ("rec_id", pa.string(), True),            # "<source_id>-R<rank>"
        ("dataset", pa.string(), True),
        ("source_kind", pa.string(), True),       # anomaly | prediction
        ("source_id", pa.string(), True),         # anomaly_id, or prediction episode id "<DS>-P<n>"
        ("incident_id", pa.string(), False),      # rca_id of the RCA incident the anomaly belongs to
        ("scope", pa.string(), True),             # as in the source anomaly / prediction
        ("scope_value", pa.string(), True),
        ("as_of", TS, True),                      # when the recommendation can first be made
        ("rank", pa.int8(), True),                # 1 = do first, within one source
        ("category", pa.string(), True),          # fault category (playbook)
        ("action_type", pa.string(), True),       # one of ACTION_TYPES
        ("action", pa.string(), True),            # what to do, concrete (names the node / rack / service)
        ("target", pa.string(), True),            # node / midplane / rack / VM / service to act on
        ("approval_required", pa.bool_(), True),  # changes the system (drain, restart ...): a human decides
        ("priority", pa.string(), True),          # Low | Medium | High
        ("priority_score", pa.float64(), True),   # 0..1, urgency x confidence x action weight (for sorting)
        ("confidence", pa.float64(), True),       # 0..1, how likely the diagnosis is right
        ("expected_impact", pa.string(), True),   # what this action prevents / restores
        ("expected_recovery_s", pa.float64(), False),
        ("recovery_basis", pa.string(), True),    # where expected_recovery_s comes from
        ("reason", pa.string(), True),            # why: diagnosis + numbers (+ RCA / prediction context)
        ("invalidated_if", pa.string(), True),    # what would prove the diagnosis wrong
        ("evidence_event_ids", pa.string(), True),  # JSON list of event_id, never empty
    ],
}

ENUMS = {
    ("events", "level"): LEVELS,
    ("events", "label_src"): LABEL_SRC,
    ("anomalies", "severity"): RISK_LEVELS,
    ("predictions", "risk_level"): RISK_LEVELS,
    ("rca", "severity"): RISK_LEVELS,
    ("rca", "confidence"): RISK_LEVELS,
    ("rca", "evidence_strength"): EVIDENCE_STRENGTH,
    ("recommendations", "priority"): RISK_LEVELS,
    ("recommendations", "action_type"): ACTION_TYPES,
    ("recommendations", "source_kind"): SOURCE_KINDS,
}
UNIQUE = {"events": ["event_id"], "anomalies": ["anomaly_id"], "incidents": ["incident_id"],
          "entities": ["dataset", "entity_id"], "rca": ["rca_id"], "recommendations": ["rec_id"]}


def arrow_schema(table: str) -> pa.Schema:
    return pa.schema([pa.field(n, t, nullable=not req) for n, t, req in TABLES[table]])


def map_level(raw: pd.Series) -> pd.DataFrame:
    """Raw level strings -> level, severity. Unknown values become INFO/0 and are reported by validate."""
    up = raw.astype("string").str.upper().str.strip()
    lvl = up.map(lambda v: LEVEL_MAP.get(v, ("INFO", 0))[0])
    sev = up.map(lambda v: LEVEL_MAP.get(v, ("INFO", 0))[1]).astype("int8")
    return pd.DataFrame({"level": lvl, "severity": sev})


def conform(df: pd.DataFrame, table: str) -> pd.DataFrame:
    """Add missing optional columns as null, order columns, cast to schema types.
    Extra `f_` feature columns are kept at the end; any other extra column is an error."""
    spec = TABLES[table]
    names = [n for n, _, _ in spec]
    extra = [c for c in df.columns if c not in names]
    bad = [c for c in extra if not c.startswith("f_")]
    if bad:
        raise ValueError(f"{table}: columns not in schema: {bad} (add them to schema.py or prefix f_)")
    out = df.copy()
    for n, _, req in spec:
        if n not in out.columns:
            if req:
                raise ValueError(f"{table}: required column missing: {n}")
            out[n] = None
    table_pa = pa.Table.from_pandas(out[names], schema=arrow_schema(table), preserve_index=False, safe=False)
    res = table_pa.to_pandas()
    # nullable ints stay nullable in pandas
    for n, t, _ in spec:
        if pa.types.is_integer(t):
            res[n] = res[n].astype({8: "Int8", 16: "Int16", 32: "Int32", 64: "Int64"}[t.bit_width])
    for c in extra:
        res[c] = df[c].values
    return res


def validate(df: pd.DataFrame, table: str) -> None:
    problems = []
    spec = TABLES[table]
    for n, _, req in spec:
        if n not in df.columns:
            problems.append(f"missing column {n}")
        elif req and df[n].isna().any():
            problems.append(f"required column {n} has {int(df[n].isna().sum())} nulls")
    for (t, col), allowed in ENUMS.items():
        if t == table and col in df.columns:
            badv = set(df[col].dropna().unique()) - set(allowed)
            if badv:
                problems.append(f"{col} has values outside {allowed}: {sorted(badv)[:5]}")
    if table in UNIQUE and all(c in df.columns for c in UNIQUE[table]):
        dups = int(df.duplicated(UNIQUE[table]).sum())
        if dups:
            problems.append(f"{UNIQUE[table]} has {dups} duplicates")
    if table == "events" and "label" in df.columns:
        badl = set(df["label"].dropna().unique()) - {0, 1}
        if badl:
            problems.append(f"label must be 0/1/null, found {badl}")
        if "label_src" in df.columns and (df["label"].notna() & df["label_src"].isna()).any():
            problems.append("label set but label_src empty")
    if table == "events" and {"severity", "level"} <= set(df.columns):
        if not df["severity"].dropna().between(0, 4).all():
            problems.append("severity outside 0..4")
    if problems:
        raise ValueError(f"{table} failed validation:\n  - " + "\n  - ".join(problems))


def write(df: pd.DataFrame, table: str, path) -> None:
    """Conform, validate, write Parquet with the exact schema."""
    df = conform(df, table)
    validate(df, table)
    df.to_parquet(path, index=False)
