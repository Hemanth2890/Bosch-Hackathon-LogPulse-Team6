"""Incident Prediction Agent (Day 2, Agent 3) as a pipeline node.

    python -m backend.agents.prediction_agent openstack bgl

Runs the prediction agent on the team schema through backend/prediction/schema_adapter.py and writes
predictions.parquet, prediction_report.json and prediction_model.joblib to data/processed/<dataset>/.
Settings: configs/prediction.yaml. Rules and definition of done: playbooks/prediction.md.
`run(state)` makes it a LangGraph node, like the other agents.
"""
import sys

from backend.config import OUT
from backend.done import lines as done_lines
from backend.prediction import schema_adapter


class PredictionAgent:
    name = "prediction"

    def analyze(self, dataset: str, out_dir=None) -> dict:
        return schema_adapter.run(dataset, out_dir)

    def run(self, state: dict) -> dict:
        """LangGraph node: {"dataset": ...} -> {"prediction": {dataset: paths + headline numbers}}."""
        ds = state["dataset"]
        try:
            r = self.analyze(ds)
        except Exception as e:  # the graph keeps going; the error is reported in the state
            return {"errors": list(state.get("errors", [])) + [f"prediction[{ds}]: {type(e).__name__}: {e}"]}
        return {"prediction": {**state.get("prediction", {}), ds: {
            "status": r.get("status"), "reason": r.get("reason"),
            "predictions": str(OUT / ds / "predictions.parquet"), "report": str(OUT / ds / "prediction_report.json"),
            "test_metrics": r.get("test_metrics"), "test_baselines": r.get("test_baselines"),
            "predictions_by_level": r.get("predictions_by_level"),
            "definition_of_done": (r.get("definition_of_done") or {}).get("summary")}}}


if __name__ == "__main__":
    for ds in sys.argv[1:] or ["openstack"]:
        r = PredictionAgent().analyze(ds)
        print(f"\n== {ds}: {r.get('status')} {r.get('reason', '')}")
        for k in ("test_metrics", "test_baselines", "time_to_failure", "predictions_by_level"):
            if k in r:
                print(f"  {k}: {r[k]}")
        if "definition_of_done" in r:
            print("  definition of done:", r["definition_of_done"]["summary"])
            print("\n".join(done_lines(r["definition_of_done"]["checks"])))
