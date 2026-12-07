"""Event-template extraction with Drain3 (online log parser).

Variables (IPs, IDs, numbers, hex, paths) are masked first so that, e.g.,
'Failed password for root from 1.2.3.4 port 5555' and '... from 5.6.7.8 port 22'
fall into the same template 'Failed password for root from <IP> port <NUM> ssh2'.
"""
from __future__ import annotations

import re

from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

MASKS = [
    (r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", "UUID"),
    (r"req-<UUID>", "REQ"),
    (r"blk_-?\d+", "BLK"),
    (r"((?<=[^A-Za-z0-9])|^)(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(:\d+)?((?=[^A-Za-z0-9])|$)", "IP"),
    (r"((?<=[^A-Za-z0-9])|^)(0x[0-9a-fA-F]+)((?=[^A-Za-z0-9])|$)", "HEX"),
    (r"((?<=[^A-Za-z0-9])|^)([0-9a-fA-F]{16,})((?=[^A-Za-z0-9])|$)", "HEX"),
    (r"((?<=[^A-Za-z0-9])|^)(/[\w\.\-]+){2,}/?", "PATH"),
    (r"((?<=[^A-Za-z0-9])|^)([\-\+]?\d+(\.\d+)?)((?=[^A-Za-z0-9])|$)", "NUM"),
]

_PARAM_TOKEN = re.compile(r"<[A-Z*]+>|<\*>")


def make_miner(sim_th: float = 0.4, depth: int = 4) -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.drain_sim_th = sim_th
    cfg.drain_depth = depth
    cfg.drain_max_children = 100
    cfg.masking_instructions = [MaskingInstruction(p, n) for p, n in MASKS]
    cfg.mask_prefix, cfg.mask_suffix = "<", ">"
    cfg.parametrize_numeric_tokens = True
    cfg.profiling_enabled = False
    return TemplateMiner(config=cfg)


def _params(template: str, content: str) -> list[str]:
    t, c = template.split(), content.split()
    if len(t) == len(c):
        return [cv for tv, cv in zip(t, c) if tv != cv and _PARAM_TOKEN.search(tv)]
    return []


def mine_templates(contents: list[str], sim_th: float = 0.4) -> tuple[list[int], list[str], list[list[str]]]:
    """Two-pass Drain3: pass 1 learns clusters online, pass 2 assigns each line the
    cluster's *final* template (templates generalise as more lines are seen)."""
    miner = make_miner(sim_th)
    ids = [miner.add_log_message(c or "<empty>")["cluster_id"] for c in contents]
    final = {cl.cluster_id: cl.get_template() for cl in miner.drain.clusters}
    templates = [final[i] for i in ids]
    params = [_params(t, c) for t, c in zip(templates, contents)]
    return ids, templates, params
