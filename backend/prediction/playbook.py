"""Prediction playbook: definition of done (playbooks/prediction.md).

The rules the agent follows (horizon, time-ordered split with embargo, threshold chosen on validation,
Medium band, time-to-failure from validation) are in configs/prediction.yaml and schema_adapter.py.
This module checks the finished report against the playbook's definition of done.
"""
from __future__ import annotations

import pandas as pd

from backend.done import check


def definition_of_done(report: dict, settings: dict) -> list[dict]:
    out = []
    if report.get("status") != "SUCCESS":
        return [check("model trained and scored", False, f"status {report.get('status')}: {report.get('reason')}")]
    h = settings["horizon_minutes"]
    sp = report.get("split", {})
    tv, vt = pd.Timestamp(sp.get("train_validation")), pd.Timestamp(sp.get("validation_test"))
    emb = float(sp.get("embargo_minutes") or 0)
    out.append(check("split is time-ordered (train < validation < test) with an embargo >= the horizon",
                     tv < vt and emb >= h, f"train ends {sp.get('train_validation')}, test starts {sp.get('validation_test')}, embargo {emb:g} min"))
    first = report.get("first_prediction_as_of")
    if first:
        ok = pd.Timestamp(first) >= tv.tz_localize(None) + pd.Timedelta(minutes=h) if tv.tzinfo else pd.Timestamp(first) >= tv + pd.Timedelta(minutes=h)
        out.append(check("no prediction is written for a time the model trained on", ok,
                         f"first as_of {first}; training ends {sp.get('train_validation')} + {h} min"))
    m, b = report.get("test_metrics") or {}, report.get("test_baselines") or {}
    pr, chance, base = m.get("pr_auc"), b.get("chance_pr_auc (= positive rate)"), b.get("component_base_rate_pr_auc")
    has_pos = bool(chance) and pr is not None
    out.append(check("test period has incidents to score against", True if has_pos else None,
                     f"test positive rate {chance}" if has_pos else "no incident in the test period: skill cannot be measured"))
    if not has_pos:
        for name in ("beats chance", "beats 'this component often fails'", "false alarms per day usable",
                     "time-to-failure beats guessing half the horizon"):
            out.append(check(name, None, "no incidents in the test period"))
        return out
    out.append(check("beats chance", pr > chance, f"test PR-AUC {pr} vs chance {chance}"))
    lift = settings["min_lift"]
    out.append(check(f"beats 'this component often fails' by >= {lift}x", base is not None and pr >= lift * base,
                     f"test PR-AUC {pr} vs component base rate {base} (needs >= {round(lift * (base or 0), 4)})"))
    fa = m.get("false_alarms_per_day")
    out.append(check(f"false alarms per day <= {settings['max_false_alarms_per_day']}",
                     None if fa is None else fa <= settings["max_false_alarms_per_day"], f"{fa} false alarms per day"))
    t = report.get("time_to_failure") or {}
    if t.get("n"):
        gain = settings.get("ttf_min_gain", 0.10)
        better = t["median_abs_error_s"] <= (1 - gain) * t["baseline_half_horizon_error_s"]
        ev = f"median error {t['median_abs_error_s']} s vs {t['baseline_half_horizon_error_s']} s on {t['n']} warned rows"
        if better:
            out.append(check(f"time-to-failure beats guessing half the horizon by >= {gain:.0%}", True, ev))
        else:   # a tie is not skill: the rule is to withhold it, and the check is that it was withheld
            out.append(check(f"time-to-failure is withheld unless it beats guessing half the horizon by >= {gain:.0%}",
                             t.get("claimed") is False, ev + "; not written to predictions.time_to_failure_s"))
    else:
        out.append(check("time-to-failure beats guessing half the horizon", None, t.get("note", "not computed")))
    return out
