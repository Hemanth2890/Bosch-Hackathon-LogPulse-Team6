"""Ingestion agent core: generic, profile-driven adapter from raw lines to the shared schema.

One adapter handles every system. Everything system-specific (line format, timestamp,
levels, entity, labels) comes from the profile in configs/datasets.yaml.
"""
from __future__ import annotations

import string
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .registry import PROJECT_ROOT, Profile
from .schema import COLUMNS, LEVELS, SEVERITY
from .templates import mine_templates

CHUNK = 250_000
_NULLISH = {"", "NULL", "null", "None", "nan", "-"}


@dataclass
class IngestStats:
    system: str
    files: list[str]
    total_lines: int = 0
    parsed_lines: int = 0
    continuation_lines: int = 0
    bad_timestamps: int = 0
    year_assumed: int | None = None
    year_rollovers: int = 0
    label_type: str = "none"
    notes: list[str] = field(default_factory=list)

    @property
    def parse_rate(self) -> float:
        return self.parsed_lines / self.total_lines if self.total_lines else 0.0

    def as_dict(self) -> dict:
        d = self.__dict__.copy()
        d["parse_rate"] = round(self.parse_rate, 4)
        return d


def _read_lines(files: list[Path], max_lines: int | None):
    n = 0
    for f in files:
        with open(f, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.rstrip("\r\n")
                if not line.strip():
                    continue
                n += 1
                yield n, line
                if max_lines and n >= max_lines:
                    return


def _template_fields(tmpl: str) -> list[str]:
    return [f for _, f, _, _ in string.Formatter().parse(tmpl) if f]


def _build_ts_strings(df: pd.DataFrame, tmpl: str, year: int | None) -> pd.Series:
    out = pd.Series("", index=df.index, dtype=object)
    for literal, fname, _, _ in string.Formatter().parse(tmpl):
        if literal:
            out = out + literal
        if fname:
            out = out + (str(year) if fname == "year" else df[fname].fillna("").astype(str))
    return out


def _needed_groups(p: Profile) -> set[str]:
    g = {"content"}
    g |= {f for f in _template_fields(p["timestamp"]["template"]) if f != "year"}
    for key in ("level_field", "component_field"):
        if p.get(key):
            g.add(p[key])
    if p.get("service"):
        g.add(p["service"]["field"])
    for e in p.get("entity", []):
        if isinstance(e, dict):
            g.add(e["field"])
    lab = p.get("labels", {})
    if lab.get("type") == "gold":
        g.add(lab["field"])
    return g


def _parse_chunk(lines: list[tuple[int, str]], regex: str, groups: set[str]) -> pd.DataFrame:
    raw = pd.Series([l for _, l in lines], dtype=object)
    ext = raw.str.extract(regex)
    keep = [c for c in ext.columns if c in groups]
    df = ext[keep].copy()
    df["raw"] = raw.values
    df["line_id"] = np.fromiter((i for i, _ in lines), dtype=np.int64, count=len(lines))
    df["_parsed"] = ext["content"].notna().values
    return df


def ingest(profile: Profile, source: str = "auto", max_lines: int | None = None,
           mine: bool = True) -> tuple[pd.DataFrame, IngestStats]:
    files = profile.resolve_files(source)
    stats = IngestStats(system=profile.key, files=[str(f.relative_to(PROJECT_ROOT)) for f in files])
    groups = _needed_groups(profile)
    regex = profile["line_regex"]

    chunks, buf = [], []
    for item in _read_lines(files, max_lines):
        buf.append(item)
        if len(buf) >= CHUNK:
            chunks.append(_parse_chunk(buf, regex, groups))
            buf = []
    if buf:
        chunks.append(_parse_chunk(buf, regex, groups))
    if not chunks:
        raise ValueError(f"{profile.key}: no lines read from {files}")
    df = pd.concat(chunks, ignore_index=True)
    for g in groups:
        if g not in df.columns:
            df[g] = None

    stats.total_lines = len(df)
    stats.parsed_lines = int(df["_parsed"].sum())

    # Lines that don't match the format (e.g. stack-trace continuations) inherit the
    # previous parsed line's fields; their whole text becomes the content.
    unparsed = ~df["_parsed"]
    stats.continuation_lines = int(unparsed.sum())
    if unparsed.any():
        ffill_cols = [c for c in groups if c != "content"]
        df[ffill_cols] = df[ffill_cols].ffill()
        df.loc[unparsed, "content"] = df.loc[unparsed, "raw"]

    # ---------------- timestamp
    ts_cfg = profile["timestamp"]
    year = ts_cfg.get("assumed_year")
    ts = pd.to_datetime(_build_ts_strings(df, ts_cfg["template"], year),
                        format=ts_cfg["format"], errors="coerce")
    stats.bad_timestamps = int(ts.isna().sum())
    ts = ts.ffill().bfill()
    if year is not None:
        stats.year_assumed = year
        back = ts.diff() < -pd.Timedelta(days=30)
        offset = back.cumsum()
        stats.year_rollovers = int(back.sum())
        for k in sorted(set(offset[offset > 0])):
            m = offset == k
            ts.loc[m] = ts.loc[m] + pd.DateOffset(years=int(k))
        stats.notes.append(f"Log has no year; assumed {year} (rolls over on backward jumps > 30 days).")
    df["timestamp"] = ts.astype("datetime64[ms]")

    # ---------------- level / severity
    content = df["content"].fillna("").astype(str)
    df["content"] = content
    lvl_field = profile.get("level_field")
    if lvl_field:
        native = df[lvl_field].fillna("").astype(str).str.strip()
        level = native.map(profile.get("level_map", {})).fillna("INFO")
    else:
        native = pd.Series([None] * len(df), dtype=object)
        level = pd.Series("INFO", index=df.index)
    sev = level.map(SEVERITY).astype(np.int8)
    rule_sev = pd.Series(-1, index=df.index, dtype=np.int8)
    for pattern, rule_level in profile.get("severity_rules", []) or []:
        m = (rule_sev < 0) & content.str.contains(pattern, regex=True)
        rule_sev[m] = SEVERITY[rule_level]
    sev = np.maximum(sev, rule_sev).astype(np.int8)
    df["severity"] = sev
    df["level"] = pd.Series(sev).map(dict(enumerate(LEVELS))).values
    df["native_level"] = native.values

    # ---------------- component / service
    comp_field = profile.get("component_field")
    df["component"] = df[comp_field].astype(str).str.strip() if comp_field else None
    svc = profile.get("service")
    if svc:
        s = df[svc["field"]].astype(str)
        if svc.get("regex"):
            s = s.str.extract(svc["regex"], expand=False).fillna(s)
        df["service"] = s.str.strip()
    else:
        df["service"] = df["component"]

    # ---------------- entity
    entity = pd.Series([None] * len(df), dtype=object)
    for rule in profile.get("entity", []) or []:
        todo = entity.isna()
        if not todo.any():
            break
        if isinstance(rule, dict):
            src = df.loc[todo, rule["field"]].astype(str)
            vals = src.str.extract(rule["regex"], expand=False) if rule.get("regex") else src
        else:
            vals = content[todo].str.extract(rule, expand=False)
        vals = vals.where(~vals.astype(str).str.strip().isin(_NULLISH))
        entity.loc[todo] = vals
    df["entity"] = entity.values
    grp = profile.get("entity_group_regex")
    df["entity_group"] = df["entity"].astype(str).str.extract(grp, expand=False).values if grp else None

    # ---------------- latency
    lat = profile.get("latency_regex")
    if lat:
        df["latency_ms"] = (pd.to_numeric(content.str.extract(lat, expand=False), errors="coerce") * 1000).astype("float32")
    else:
        df["latency_ms"] = np.float32(np.nan)

    # ---------------- labels
    _apply_labels(df, profile, stats)

    df["system"] = profile.key
    if mine:
        tid, tmpl, params = mine_templates(content.tolist())
        df["template_id"] = np.asarray(tid, dtype=np.int32)
        df["template"] = tmpl
        df["params"] = params
    else:
        df["template_id"], df["template"], df["params"] = -1, None, [[] for _ in range(len(df))]

    df = df.sort_values(["timestamp", "line_id"], kind="stable").reset_index(drop=True)
    return df[COLUMNS], stats


def _apply_labels(df: pd.DataFrame, profile: Profile, stats: IngestStats) -> None:
    lab = profile.get("labels", {"type": "none"})
    kind = lab.get("type", "none")
    df["alert_type"] = None
    if kind == "gold":
        v = df[lab["field"]].astype(str).str.strip()
        is_anom = v != lab.get("normal_value", "-")
        df["label"] = is_anom.astype(np.int8)
        df.loc[is_anom, "alert_type"] = v[is_anom]
        df["label_source"] = "gold"
        stats.label_type = "gold (per line)"
        return
    if kind == "instance_list":
        f = PROJECT_ROOT / lab["file"]
        if f.exists():
            ids = set(pd.Series(f.read_text(encoding="utf-8", errors="replace").split())
                      .str.extract(lab["id_regex"], expand=False).dropna())
            line_ids = df["content"].str.extract(lab["id_regex"], expand=False)
            df["label"] = line_ids.isin(ids).astype(np.int8)
            df["label_source"] = "gold"
            stats.label_type = f"gold (anomalous instance list, {len(ids)} ids)"
            return
        stats.notes.append(f"Label file {lab['file']} not present (sample data): using silver labels.")
    # No ground truth: silver labels from the curated severity rules (severity >= ERROR).
    df["label"] = (df["severity"] >= SEVERITY["ERROR"]).astype(np.int8)
    df["label_source"] = "silver"
    stats.label_type = "silver (curated rules: severity >= ERROR)"


def save_parquet(df: pd.DataFrame, path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq
    from .schema import LOG_SCHEMA
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    out["params"] = out["params"].apply(lambda x: [str(v) for v in x] if isinstance(x, (list, tuple, np.ndarray)) else [])
    table = pa.Table.from_pandas(out, schema=LOG_SCHEMA, preserve_index=False)
    pq.write_table(table, path)
