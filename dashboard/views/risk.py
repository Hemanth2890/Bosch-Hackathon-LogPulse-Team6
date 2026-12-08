"""Risk forecast: the Prediction agent's estimate of an incident within the next 30 minutes, and whether it has skill."""
import altair as alt
import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
st.title("Risk forecast")
rep = data.agent_reports(ds).get("prediction", {})
try:
    pr = data.predictions(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    if rep.get("reason"):
        st.caption(f"Prediction agent: {rep.get('status')}: {rep['reason']}")
    st.stop()

h = rep.get("horizon_minutes", 30)
ui.md(f'<p class="lp-sub">For every component (whole system, service, rack) and time window, the Prediction agent '
      f'estimates the risk of an incident in the next {h} minutes, using only data up to that moment. It trained on '
      f'the first 60% of the record and chose its alert threshold on the next 20%. Only the last 20% is scored. '
      f'Shown here: Medium and High risk only, and only after the training period.</p>')

m, b = rep.get("test_metrics") or {}, rep.get("test_baselines") or {}
chance, base = b.get("chance_pr_auc (= positive rate)"), b.get("component_base_rate_pr_auc")
ui.stats([("High alerts", ui.num(int((pr["risk_level"] == "High").sum()))),
          ("Medium", ui.num(int((pr["risk_level"] == "Medium").sum()))),
          ("test PR-AUC", "—" if m.get("pr_auc") is None else f"{m['pr_auc']:.3f}"),
          ("incidents warned about", "—" if m.get("recall") is None else f"{m['recall']:.0%}"),
          ("false alarms per day", "—" if m.get("false_alarms_per_day") is None else f"{m['false_alarms_per_day']:.1f}")])

used = "predictions used" in " ".join((data.agent_reports(ds).get("recommendation", {}).get("inputs") or {}).get("notes") or [])
if m.get("pr_auc") is None:
    ui.verdict("Skill cannot be measured",
               "The scored period has no labelled incident, so nothing shows whether these risks come true. "
               "The Recommendation agent does not use them.", "bad")
else:
    lift = m["pr_auc"] / base if base else None
    body = (f"Test PR-AUC {m['pr_auc']:.3f} against {chance:.3f} by chance and {base:.3f} for “this component "
            f"often fails” (its past incident rate). ")
    if lift is not None and lift < 1.25:
        body += ("It beats chance but barely beats the component's own history: the model mostly learns which parts "
                 "fail often, not when they will fail. ")
    body += ("The Recommendation agent uses these predictions." if used else
             "The Recommendation agent therefore ignores them; it uses predictions only when they beat both baselines by 1.25 times.")
    ui.verdict("Does it beat simple baselines?", body, "good" if used else "bad")
t = rep.get("time_to_failure") or {}
if t.get("n"):
    st.caption(f"Time to failure: estimated {ui.dur(t['estimate_s'].get('High'))} (High) and "
               f"{ui.dur(t['estimate_s'].get('Medium'))} (Medium), the median on validation. On {t['n']} warned test rows "
               f"that did lead to an incident it was off by {ui.dur(t['median_abs_error_s'])}; guessing half the "
               f"horizon is off by {ui.dur(t['baseline_half_horizon_error_s'])}.")
ui.definition_of_done(rep, "playbooks/prediction.md")

if pr.empty:
    ui.empty("No Medium or High risk", "Every window after training was Low risk.")
    st.stop()

day = pr.assign(day=pr["as_of"].dt.floor("D")).groupby(["day", "risk_level"]).size().reset_index(name="windows")
st.altair_chart(alt.Chart(day).mark_bar().encode(
    x=alt.X("day:T", title=None), y=alt.Y("windows:Q", title="windows at risk"),
    color=alt.Color("risk_level:N", title="Risk", scale=alt.Scale(domain=["High", "Medium"],
                                                                 range=[ui.SEV["High"][0], ui.SEV["Medium"][0]])),
    tooltip=["day:T", "risk_level:N", "windows:Q"]).properties(height=200), width="stretch")

f1, f2 = st.columns([1, 2])
lv = f1.segmented_control("Risk", ["High", "Medium"], selection_mode="multi", default=["High"], key=f"pl_{ds}")
scopes = sorted((pr["scope"] + ":" + pr["scope_value"]).unique())
sc = f2.multiselect("Component", scopes, key=f"pc_{ds}", placeholder="All components")
v = pr[pr["risk_level"].isin(lv or ["High", "Medium"])]
if sc:
    v = v[(v["scope"] + ":" + v["scope_value"]).isin(sc)]
v = v.sort_values("as_of", ascending=False)


def factors(fs) -> str:
    return ", ".join(f"{f['feature']} ({f['value']})" for f in fs)


st.caption(f"{len(v):,} windows, newest first.")
st.dataframe(pd.DataFrame({
    "As of": v["as_of"], "Component": v["scope"] + ":" + v["scope_value"], "Risk": v["risk_level"],
    "Score": v["risk_score"].round(3), "Incident expected in": v["time_to_failure_s"].map(ui.dur),
    "Pushing the risk up": v["top_factors"].map(factors), "Evidence lines": v["evidence_event_ids"].map(len)}),
    hide_index=True, width="stretch", height=320,
    column_config={"As of": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm"),
                   "Pushing the risk up": st.column_config.TextColumn(width="large")})
st.caption("Scores are not calibrated probabilities (balanced class weights push them up); read the risk level.")
