"""Grade the Advisor on questions whose answers are known from the published reports.

    python -m backend.advisor.evaluate bgl          (needs GEMINI_API_KEY; ~12 questions, a few minutes on the free tier)

A question passes when the answer contains every expected fact (any one spelling of it) and cites no id
that is missing from the evidence (the Advisor itself swaps such answers for the template; those are counted). Writes data/processed/<ds>/advisor_eval.json.
"""
from __future__ import annotations

import json
import re
import sys
import time

from backend.advisor.agent import Advisor, AdvisorError
from backend.advisor.tools import ROOT, Store, call

PAUSE_S = 6      # stay under the free tier's requests-per-minute limit


def questions(store: Store, ds: str) -> list[dict]:
    """Expected facts are read from the published reports, so the set follows a re-publish."""
    rep = {a: call(store, "agent_report", {"dataset": ds, "agent": a})
           for a in ("log_analysis", "correlation", "prediction", "recommendation")}
    test = lambda a, name: next((t for t in rep[a].get("tests", []) if t["name"] == name), {})  # noqa: E731
    kpi = lambda a, label: next((k["value"] for k in rep[a].get("kpis", []) if k["label"] == label), None)  # noqa: E731
    top = call(store, "count", {"dataset": ds, "kind": "incidents", "group_by": "top_cause"}).get("counts", {})
    inc = call(store, "search", {"dataset": ds, "kind": "incidents", "confidence": "High", "sort": "highest", "limit": 1})
    ov = call(store, "overview", {"dataset": ds})

    def num(v, pct=False):
        if v is None:
            return []
        v = float(v)
        out = {f"{v:,.0f}", f"{v:.0f}"} if v == int(v) and v > 20 else {f"{v:.3f}".rstrip("0").rstrip("."), f"{v:.2f}"}
        if pct or v <= 1:
            out |= {f"{100 * v:.1f}%", f"{100 * v:.0f}%"}
        return sorted(out)

    q = [
        {"q": "How many log lines and labelled failures does this dataset have?",
         "expect": [num(ov.get("events")), num(ov.get("labelled_failures"))]},
        {"q": "How many anomalies did the log analysis agent find, and how many are High severity?",
         "expect": [num(kpi("log_analysis", "Anomalies")), num(kpi("log_analysis", "High severity"))]},
        {"q": "Which component is most often the root cause of incidents?",
         "expect": [[next(iter(top), "?")]]},
        {"q": "What is the prediction agent's PR-AUC on the test period and what does it compare with?",
         "expect": [num(test("prediction", "Beats chance (PR-AUC)").get("value")),
                    num(test("prediction", "Beats chance (PR-AUC)").get("baseline"))]},
        {"q": "Is the time-to-failure estimate used? Why or why not?",
         "expect": [["withheld", "not used", "not shown", "isn't used", "is not used", "hidden"]]},
        {"q": "How often are High-confidence incidents real failures?",
         "expect": [num(test("correlation", "High confidence means real").get("value"), pct=True)]},
        {"q": "How often does the recommendation agent diagnose the right fault, versus the baseline?",
         "expect": [num(test("recommendation", "Diagnoses the right fault").get("value"), pct=True),
                    num(test("recommendation", "Diagnoses the right fault").get("baseline"), pct=True)]},
        {"q": "What is Isolation Forest and why is it used here?",
         "expect": [["unusual", "unsupervised", "isolat"]]},
        {"q": "Are the labels used to detect anomalies?",
         "expect": [["only", "grade", "scor", "evaluat"]]},
    ]
    weak = [t["name"] for a in rep.values() for t in a.get("tests", []) if t.get("verdict") == "weak"]
    if weak:
        q.append({"q": "Which tested results are weak?",
                  "expect": [[w, w.lower().replace("time to failure", "time-to-failure")] for w in weak]})
    if inc.get("rows"):
        r = inc["rows"][0]
        q.append({"q": f"Explain incident {r['rca_id']}: what is the root cause and where?",
                  "expect": [[r["top_cause"]], [r["rca_id"]]]})
        q.append({"q": "Show the most confident High-confidence incident and what we should do about it.",
                  "expect": [[r["rca_id"], "BGL-C", "OPENSTACK-C"]]})
    return [x for x in q if all(x["expect"])]          # drop questions this dataset has no answer for


def grade(answer: str, expect: list[list[str]]) -> list[bool]:
    low = answer.lower().replace(" ", " ")
    norm = re.sub(r"(?<=\d),(?=\d{3})", "", low)
    def has(o: str) -> bool:
        o = o.lower()
        if re.fullmatch(r"[\d.,%]+", o):                    # numbers: whole-number match, not a substring of another
            o = o.replace(",", "")
            if re.search(rf"(?<![\d.]){re.escape(o)}(?![\d])", norm):
                return True
            if "." in o and not o.endswith("%"):             # 0.0478 in the answer counts for 0.048
                k = len(o.split(".")[1])
                return any(round(float(n), k) == float(o) for n in re.findall(r"(?<![\d.])\d+\.\d+", norm))
            return False
        return o in low
    return [any(has(o) for o in opts) for opts in expect if opts]


def main(ds: str) -> dict:
    store = Store()
    adv = Advisor()
    rows = []
    for item in questions(store, ds):
        t0 = time.time()
        try:
            r = adv.ask(item["q"], ds)
        except AdvisorError as e:
            rows.append({"q": item["q"], "error": str(e), "pass": False})
            print("ERROR", e)
            if "key" in str(e).lower():
                break
            continue
        facts = grade(r["answer"], item["expect"])
        invented = [n for n in r["notes"] if "not in the evidence" in n]     # the Advisor replaced that answer
        ok = all(facts)
        rows.append({"q": item["q"], "pass": ok, "facts_found": f"{sum(facts)}/{len(facts)}",
                     "invented_ids_caught": invented, "plan": r["plan"], "parsed_by": r["parsed_by"],
                     "worded_by": r["worded_by"], "seconds": round(time.time() - t0, 1), "answer": r["answer"]})
        print(("PASS " if ok else "FAIL ") + item["q"], rows[-1]["facts_found"], r["parsed_by"], "/", r["worded_by"])
        time.sleep(PAUSE_S)
    graded = [r for r in rows if "error" not in r]
    out = {"dataset": ds, "model": adv.s.get("model"), "questions": len(rows),
           "passed": sum(r["pass"] for r in rows), "made_up_ids_caught": sum(bool(r.get("invented_ids_caught")) for r in graded),
           "worded_by_llm": sum(str(r.get("worded_by", "")).startswith("LLM") for r in graded),
           "rows": rows}
    p = ROOT / "data" / "processed" / ds / "advisor_eval.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\n{out['passed']}/{out['questions']} passed, {out['made_up_ids_caught']} answers with made-up ids caught -> {p}")
    return out


if __name__ == "__main__":
    for d in sys.argv[1:] or ["bgl"]:
        main(d)
