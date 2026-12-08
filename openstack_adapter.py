"""OpenStack (Loghub) adapter -> common events table.

Usage:
    python openstack_adapter.py [raw_dir] [out_dir]
    (defaults: current folder, and <raw_dir>/processed)

<raw_dir> must contain openstack_normal1.log, openstack_normal2.log,
openstack_abnormal.log and anomaly_labels.txt (the Loghub/Zenodo archive).

Labels: Loghub labels VM *instances*, not lines. anomaly_labels.txt lists the
instance IDs with injected anomalies (all in openstack_abnormal.log).
  - normal1/normal2 files          -> label 0, label_src "file"
  - abnormal file, line has an ID  -> label 1 if ID is listed else 0, label_src "instance"
  - abnormal file, no instance ID  -> label null, label_src "unknown"
"""
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))          # schema.py next to this file
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # or one folder up (repo root)
from schema import map_level, write  # noqa: E402
from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

DATASET = "openstack"
FILES = ["openstack_normal1.log", "openstack_normal2.log", "openstack_abnormal.log"]

# <source_file> <date> <time> <pid> <LEVEL> <component> [<ctx>] <message>
# ctx is optional: traceback continuation lines have no [ ... ] block.
LINE_RX = re.compile(
    r"^(?P<source>\S+) (?P<date>\d{4}-\d{2}-\d{2}) (?P<time>\d{2}:\d{2}:\d{2}\.\d+) "
    r"(?P<pid>\d+) (?P<level>[A-Z]+) (?P<component>\S+)"
    r"(?: \[(?P<ctx>[^\]]*)\])?(?: (?P<msg>.*))?$"
)
INSTANCE_RX = re.compile(r"\[instance: ([0-9a-f-]{36})\]")
REQ_RX = re.compile(r"^(req-[0-9a-f-]{36})")
LATENCY_RX = re.compile(r"time: ([\d.]+)")
STATUS_RX = re.compile(r"status: (\d{3})")
DURATION_RX = re.compile(r"Took ([\d.]+) seconds to (spawn|build|deallocate network|destroy)")
UUID_RX = re.compile(r"^[0-9a-f-]{36}$")



def load_labels(raw_dir: Path) -> set:
    lines = (raw_dir / "anomaly_labels.txt").read_text().splitlines()
    return {l.strip() for l in lines if UUID_RX.match(l.strip())}


def parse_file(path: Path):
    """Yield one dict per event; traceback continuation lines are merged
    into the preceding event instead of being dropped."""
    events, unparsed = [], 0
    with open(path, errors="replace") as fh:
        for line_no, line in enumerate(fh, start=1):
            line = line.rstrip("\n")
            m = LINE_RX.match(line)
            if not m:
                unparsed += 1
                if events:  # attach anything unrecognised to the previous event
                    events[-1]["raw"] += "\n" + line
                continue
            g = m.groupdict()
            prev = events[-1] if events else None
            is_continuation = (
                g["ctx"] is None and prev is not None and prev["pid"] == g["pid"]
                and prev["_ts"] == g["date"] + " " + g["time"]
                and prev["component"] == g["component"]
            )
            if is_continuation:
                prev["message"] += "\n" + (g["msg"] or "")
                prev["raw"] += "\n" + line
                prev["n_lines"] += 1
                continue
            events.append({
                "source_file": path.name, "line_no": line_no,
                "_ts": g["date"] + " " + g["time"],
                "service": g["source"].split(".log")[0],  # nova-api / nova-compute / nova-scheduler
                "pid": g["pid"], "level_raw": g["level"],
                "component": g["component"], "ctx": g["ctx"] or "",
                "message": g["msg"] or "", "raw": line, "n_lines": 1,
            })
    return events, unparsed


def mask_template_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.masking_instructions = [
        MaskingInstruction(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "UUID"),
        MaskingInstruction(r"\b[0-9a-f]{32,40}\b", "HEX"),
        # a comma-separated list of IPs ("10.11.10.1,10.11.21.137") is ONE value, not a different message
        MaskingInstruction(r"(\d{1,3}\.){3}\d{1,3}(,(\d{1,3}\.){3}\d{1,3})*", "IP"),
        MaskingInstruction(r"(/[\w.-]+)+", "PATH"),
        MaskingInstruction(r"\b\d+(\.\d+)?\b", "NUM"),
    ]
    # Tuned with eval/parsing_benchmark.py on Loghub's OpenStack 2k sample: grouping accuracy
    # 0.30 -> 0.88. Similarity 0.7 + depth 5 keep short messages apart ("Creating image" vs
    # "Terminating instance", "VM Started" vs "VM Paused"); '"' as a delimiter separates the
    # HTTP method in request lines (GET / POST / DELETE).
    cfg.drain_sim_th = 0.7
    cfg.drain_depth = 5
    cfg.drain_extra_delimiters = ['"']
    cfg.profiling_enabled = False
    return TemplateMiner(config=cfg)


WORD = re.compile(r"^[A-Za-z][A-Za-z_-]*$")


def split_closed_wildcards(templates: pd.Series, messages: pd.Series, miner: TemplateMiner,
                           max_values: int = 6) -> pd.Series:
    """Drain merges messages that differ in ONE word ("VM Started" / "VM Paused" -> "VM <*>").
    Where a template's <*> slot only ever holds a few plain words, put the word back, so each
    action gets its own template (as in Loghub's reference templates). Open slots (ids,
    numbers, free text) stay <*>. Returns the new template text per row."""
    out = templates.astype(str).copy()
    for tpl in [t for t in out.unique() if "<*>" in t]:
        rows = out.index[out == tpl]
        params = [[p.value for p in (miner.extract_parameters(tpl, m, exact_matching=False) or []) if p.mask_name == "*"]
                  for m in messages.loc[rows]]
        n = tpl.count("<*>")
        if any(len(p) != n for p in params):
            continue                                        # could not align: leave as is
        closed = [i for i in range(n)
                  if 2 <= len({p[i] for p in params}) <= max_values and all(WORD.match(p[i]) for p in params)]
        if not closed:
            continue
        for r, p in zip(rows, params):
            parts = tpl.split("<*>")
            text = parts[0]
            for i in range(n):
                text += (p[i] if i in closed else "<*>") + parts[i + 1]
            out.at[r] = text
    return out


def build(raw_dir: Path) -> pd.DataFrame:
    labels = load_labels(raw_dir)
    rows, stats = [], {}
    for f in FILES:
        ev, unparsed = parse_file(raw_dir / f)
        stats[f] = {"events": len(ev), "unparsed_lines": unparsed,
                    "merged_traceback_lines": sum(e["n_lines"] - 1 for e in ev)}
        rows.extend(ev)
    df = pd.DataFrame(rows)

    df["dataset"] = DATASET
    df["ts"] = pd.to_datetime(df.pop("_ts"))  # logs carry no zone; kept as naive local time
    df[["level", "severity"]] = map_level(df["level_raw"])
    df["host"] = None  # host is not present in this dataset
    df["trace_id"] = df["ctx"].str.extract(REQ_RX)[0]
    df["entity_id"] = df["message"].str.extract(INSTANCE_RX)[0]
    df["latency_ms"] = df["message"].str.extract(LATENCY_RX)[0].astype(float) * 1000
    df["status_code"] = df["message"].str.extract(STATUS_RX)[0].astype("Int16")
    dur = df["message"].str.extract(DURATION_RX)
    df["duration_s"] = dur[0].astype(float)
    df["duration_kind"] = dur[1].str.replace(" ", "_")  # spawn / build / destroy / deallocate_network (matches events.parquet)

    # labels
    abnormal = df["source_file"].eq("openstack_abnormal.log")
    has_inst = df["entity_id"].notna()
    df["label"] = pd.array([pd.NA] * len(df), dtype="Int8")
    df.loc[~abnormal, "label"] = 0
    df.loc[abnormal & has_inst, "label"] = df.loc[abnormal & has_inst, "entity_id"].isin(labels).astype(int)
    df["label_src"] = "unknown"
    df.loc[~abnormal, "label_src"] = "file"
    df.loc[abnormal & has_inst, "label_src"] = "instance"
    df["label_type"] = None
    df.loc[df["label"] == 1, "label_type"] = "injected_vm_anomaly"

    # templates (first line of the message only, so tracebacks don't explode templates)
    miner = mask_template_miner()
    first_line = df["message"].str.split("\n").str[0]
    tids, tpls = [], []
    for msg in first_line:
        r = miner.add_log_message(msg)
        tids.append(r["cluster_id"])
    clusters = {c.cluster_id: c.get_template() for c in miner.drain.clusters}
    base = pd.Series([clusters[t] for t in tids], index=df.index)
    df["template"] = split_closed_wildcards(base, first_line, miner)
    # same id as before for unsplit templates; "OS-<n>-<word>" for each word of a split one
    split = df["template"] != base
    df["template_id"] = [f"OS-{t}" for t in tids]
    if split.any():
        df.loc[split, "template_id"] = (df.loc[split, "template_id"] + "-"
                                        + df.loc[split, "template"].factorize()[0].astype(str))

    df = df.sort_values(["ts", "source_file", "line_no"]).reset_index(drop=True)
    df["event_id"] = DATASET + ":" + df["source_file"].str.replace(".log", "", regex=False) + ":" + df["line_no"].astype(str)

    df = df.drop(columns=["pid", "ctx", "n_lines"])
    return df, stats, len(labels)


def validate(df: pd.DataFrame, n_labeled_ids: int):
    assert df["event_id"].is_unique, "event_id not unique"
    assert df["ts"].notna().all(), "missing timestamps"
    found = df.loc[df["label"] == 1, "entity_id"].nunique()
    assert found == n_labeled_ids, f"only {found}/{n_labeled_ids} labeled instances found"


if __name__ == "__main__":
    # defaults: logs in the current folder, output to .\processed
    raw_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else raw_dir / "processed"
    missing = [f for f in FILES + ["anomaly_labels.txt"] if not (raw_dir / f).exists()]
    if missing:
        sys.exit(f"Missing in {raw_dir.resolve()}: {missing}\n"
                 "Usage: python openstack_adapter.py <folder with the OpenStack logs> [output folder]")
    out_dir.mkdir(parents=True, exist_ok=True)
    df, stats, n_ids = build(raw_dir)
    validate(df, n_ids)
    write(df, "events", out_dir / "events.parquet")  # conforms + validates against schema.py
    print("files:", stats)
    print("events:", len(df), "| templates:", df["template_id"].nunique())
    print("labels:", df["label"].value_counts(dropna=False).to_dict())
    print("label_src:", df["label_src"].value_counts().to_dict())
    print("written:", (out_dir / "events.parquet").resolve())
