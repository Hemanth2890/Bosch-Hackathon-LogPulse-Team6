"""Run the full Day 1 pipeline through the LangGraph multi-agent graph.

    python run_day1.py                         # all 6 systems, full data if downloaded else 2k samples
    python run_day1.py --systems bgl openstack
    python run_day1.py --source full --max-lines 500000
    python run_day1.py --llm                   # let a local Ollama model write the narrative
    python run_day1.py --graph                 # print the LangGraph diagram (Mermaid) and exit
    python run_day1.py --no-graph              # same agents, sequential, without LangGraph
"""
from __future__ import annotations

import argparse
import sys
import time
import warnings

warnings.filterwarnings("ignore")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--systems", nargs="*", help="registry keys (default: all in configs/datasets.yaml)")
    ap.add_argument("--source", choices=["auto", "sample", "full"], default="auto")
    ap.add_argument("--max-lines", type=int, default=None)
    ap.add_argument("--llm", action="store_true", help="use a local Ollama model for the narrative only")
    ap.add_argument("--graph", action="store_true")
    ap.add_argument("--no-graph", action="store_true", help="run the same agents sequentially without LangGraph")
    args = ap.parse_args()

    from logpulse.graph import mermaid, run_day1, run_sequential
    if args.graph:
        print(mermaid())
        return 0

    t0 = time.time()

    def on_update(update: dict) -> None:
        for node, delta in update.items():
            for step in (delta or {}).get("trace", []):
                who = f"{step['agent']}" + (f"[{step['system']}]" if step["system"] else "")
                print(f"  {who:28s} {step['message']}  ({step['seconds']}s)", flush=True)

    if args.no_graph:
        print("LogPulse Day 1 - sequential run (no LangGraph)")
        state = run_sequential(args.systems, args.source, args.max_lines, args.llm)
        on_update({"all": {"trace": state["trace"]}})
    else:
        print("LogPulse Day 1 - LangGraph run")
        state = run_day1(args.systems, args.source, args.max_lines, args.llm, on_update=on_update)
    print(f"\nDone in {time.time() - t0:.1f}s")
    from logpulse.agents import PROCESSED, write_json
    write_json({"trace": state.get("trace", []), "errors": state.get("errors", []),
                "seconds": round(time.time() - t0, 1), "source": args.source}, PROCESSED / "run_trace.json")
    for e in state.get("errors", []):
        print(f"  ! {e['agent']}[{e.get('system')}]: {e['error']}")
    ins = state.get("insight", {})
    if ins.get("status") == "ok":
        print("\nKey findings:")
        for line in ins["overall"]:
            print(f"  - {line}")
        print("\nReports:", ", ".join(ins["reports"][:2]))
        print("Dashboard: streamlit run app.py")
    return 1 if state.get("errors") and ins.get("status") != "ok" else 0


if __name__ == "__main__":
    sys.exit(main())
