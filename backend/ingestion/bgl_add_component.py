"""Fill `component` for BGL so both datasets use service + component the same way.

OpenStack: service = nova-api / nova-compute / nova-scheduler, component = the logger inside it.
BGL:       service = KERNEL / APP / MMCS ...,           component = the hardware unit inside it,
           taken from the host name:
             R30-M0-N9-C:J16-U01 -> compute_node      R30-M0-N9-I:J18-U11 -> io_node
             R30-M0-N9           -> node_card         R27-M1-L3-U18-C     -> link_card
             R05-M0-S            -> service_card      R07-M1 -> midplane, R76 -> rack
             no host             -> control_system

Usage:  python bgl_add_component.py <events_bgl.parquet> [output.parquet]
Run it once on the BGL adapter's output (or call add_component() inside the adapter).
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root (schema.py)
from schema import write  # noqa: E402

HOST_RX = (r"^(?P<rack>R\d{2})(?:-(?P<midplane>M[01])(?:-(?P<board>[NL][0-9A-Fa-f]|S)"
           r"(?:-(?P<node_type>[CI]):(?P<slot>J\d{2}-U\d{2}))?)?)?")


def add_component(df: pd.DataFrame) -> pd.DataFrame:
    h = df["host"].astype("string")
    p = h.str.extract(HOST_RX)
    board = p["board"].str[0]
    conditions = [
        h.isna(),
        p["node_type"].eq("C"),
        p["node_type"].eq("I"),
        board.eq("L"),
        board.eq("S"),
        board.eq("N"),
        p["midplane"].notna(),
        p["rack"].notna(),
    ]
    choices = ["control_system", "compute_node", "io_node", "link_card",
               "service_card", "node_card", "midplane", "rack"]
    out = df.copy()
    out["component"] = np.select([c.fillna(False).to_numpy() for c in conditions], choices, default="unknown")
    return out


if __name__ == "__main__":
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else src
    df = add_component(pd.read_parquet(src))
    write(df, "events", dst)   # conforms + validates against schema.py
    print(df.groupby(["component"]).agg(events=("event_id", "size"), alert_lines=("label", "sum")).to_string())
    print("written:", dst.resolve())
