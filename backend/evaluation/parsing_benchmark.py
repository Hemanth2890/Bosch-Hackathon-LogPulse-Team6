"""Parsing benchmark: our Drain3 template extraction vs Loghub's reference templates.

For each Loghub 2k sample (<Dataset>/<Dataset>_2k.log_structured.csv, 2,000 lines with the
correct EventId per line), run Drain3 with the SAME settings as our adapters (one setting
for every dataset, no per-dataset tuning) and score:

  grouping accuracy (GA)  share of lines whose predicted group contains exactly the same
                          lines as their reference group (Zhu et al., ICSE-SEIP 2019)
  templates               predicted vs reference number of templates

Three settings are scored (PROFILES below):
  current        exactly what our adapters use today (depth 4, similarity 0.5, no extra delimiters)
  uniform        one improved setting for every dataset (depth 5, similarity 0.7, quote/comma/= delimiters)
  per_dataset    uniform, plus dataset-specific fixes where a dataset needs them (OpenStack:
                 lists of IPs masked as one value; BGL: keeps the current setting, which suits it)
  final          per_dataset + split_closed_wildcards where a dataset enables it (SPLIT_DATASETS):
                 a <*> that only ever holds a few plain words is split back into one template per
                 word, as openstack_adapter.py does. Not on by default: in Linux and OpenSSH such
                 slots hold user names, which must stay variables (GA drops there).

Usage:  python parsing_benchmark.py <loghub repo folder> [out.csv]
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

CATEGORY = {
    "HDFS": "Distributed systems", "Hadoop": "Distributed systems", "Spark": "Distributed systems",
    "Zookeeper": "Distributed systems", "OpenStack": "Distributed systems",
    "BGL": "Supercomputers", "HPC": "Supercomputers", "Thunderbird": "Supercomputers",
    "Windows": "Operating systems", "Linux": "Operating systems", "Mac": "Operating systems",
    "Android": "Mobile systems", "HealthApp": "Mobile systems",
    "Apache": "Server applications", "OpenSSH": "Server applications",
    "Proxifier": "Standalone software",
}


IP = r"(\d{1,3}\.){3}\d{1,3}"
IP_LIST = r"(\d{1,3}\.){3}\d{1,3}(,(\d{1,3}\.){3}\d{1,3})*"
CURRENT = {"depth": 4, "sim_th": 0.5, "delims": [], "ip": IP}
UNIFORM = {"depth": 5, "sim_th": 0.7, "delims": ['"', ",", "="], "ip": IP}
PER_DATASET = {"OpenStack": {"depth": 5, "sim_th": 0.7, "delims": ['"'], "ip": IP_LIST},
               "BGL": CURRENT}
SPLIT_DATASETS = {"OpenStack"}
PROFILES = {"current": lambda name: CURRENT,
            "uniform": lambda name: UNIFORM,
            "per_dataset": lambda name: PER_DATASET.get(name, UNIFORM)}


def miner(sim_th: float = 0.5, depth: int = 4, delims: list | None = None, ip: str = IP) -> TemplateMiner:
    """Drain3 with the masking used by our adapters (ingest/openstack_adapter.py)."""
    cfg = TemplateMinerConfig()
    cfg.masking_instructions = [
        MaskingInstruction(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "UUID"),
        MaskingInstruction(r"\b[0-9a-f]{32,40}\b", "HEX"),
        MaskingInstruction(ip, "IP"),
        MaskingInstruction(r"(/[\w.-]+)+", "PATH"),
        MaskingInstruction(r"\b\d+(\.\d+)?\b", "NUM"),
    ]
    cfg.drain_sim_th = sim_th
    cfg.drain_depth = depth
    cfg.drain_extra_delimiters = list(delims or [])
    cfg.profiling_enabled = False
    return TemplateMiner(config=cfg)


WORD = re.compile(r"^[A-Za-z][A-Za-z_-]*$")


def split_closed_wildcards(templates: pd.Series, messages: pd.Series, miner: TemplateMiner, max_values: int = 6) -> pd.Series:
    """Same as openstack_adapter.split_closed_wildcards."""
    out = templates.astype(str).copy()
    for tpl in [t for t in out.unique() if "<*>" in t]:
        rows = out.index[out == tpl]
        params = [[p.value for p in (miner.extract_parameters(tpl, m, exact_matching=False) or []) if p.mask_name == "*"]
                  for m in messages.loc[rows]]
        n = tpl.count("<*>")
        if any(len(p) != n for p in params):
            continue
        closed = [i for i in range(n) if 2 <= len({p[i] for p in params}) <= max_values and all(WORD.match(p[i]) for p in params)]
        if not closed:
            continue
        for r, p in zip(rows, params):
            parts = tpl.split("<*>")
            text = parts[0]
            for i in range(n):
                text += (p[i] if i in closed else "<*>") + parts[i + 1]
            out.at[r] = text
    return out


def grouping_accuracy(truth: pd.Series, pred: pd.Series) -> float:
    """A line counts as correct when its predicted group == its reference group (as sets of lines)."""
    t_groups, p_groups = defaultdict(set), defaultdict(set)
    for i, (t, p) in enumerate(zip(truth, pred)):
        t_groups[t].add(i)
        p_groups[p].add(i)
    correct = 0
    for members in p_groups.values():
        t = truth.iloc[next(iter(members))]
        if members == t_groups[t]:
            correct += len(members)
    return correct / len(truth)


def run(repo: Path) -> pd.DataFrame:
    rows = []
    for csv in sorted(repo.glob("*/*_2k.log_structured.csv")):
        name = csv.parent.name
        df = pd.read_csv(csv, dtype=str, keep_default_na=False)
        row = {"dataset": name, "category": CATEGORY.get(name, "?"), "lines": len(df),
               "templates_true": df["EventId"].nunique()}
        for prof, pick in list(PROFILES.items()) + [("final", PROFILES["per_dataset"])]:
            m = miner(**pick(name))
            ids = [m.add_log_message(c)["cluster_id"] for c in df["Content"]]
            if prof == "final" and name in SPLIT_DATASETS:
                tpl = {c.cluster_id: c.get_template() for c in m.drain.clusters}
                pred = split_closed_wildcards(pd.Series([tpl[i] for i in ids]), df["Content"], m)
            else:
                pred = pd.Series(ids)
            row[f"GA_{prof}"] = round(grouping_accuracy(df["EventId"], pred), 3)
            row[f"templates_{prof}"] = int(pred.nunique())
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["category", "dataset"]).reset_index(drop=True)


if __name__ == "__main__":
    import logging
    logging.disable(logging.INFO)
    repo = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("parsing_benchmark.csv")
    res = run(repo)
    res.to_csv(out, index=False)
    print(res.to_string(index=False))
    for prof in list(PROFILES) + ["final"]:
        c = res[f"GA_{prof}"]
        print(f"{prof:12s} mean GA {c.mean():.3f} | >= 0.9 on {int((c >= 0.9).sum())}/{len(res)} datasets")
