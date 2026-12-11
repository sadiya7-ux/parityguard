import streamlit as st

from ui.data_loader import to_diff_dataframe
from ui.review_store import load_decisions, save_decision
from ui.verification import risk_category


def render(module: str, diffs: list[dict]) -> None:
    module_diffs = [dict(d) for d in diffs if str(d.get("module", module)).upper() == module]
    for d in module_diffs:
        match = d.get("match")
        if isinstance(match, str):
            match = match.lower() == "true"
        d["risk_category"], d["_severity"] = risk_category(
            d.get("cobol", d.get("expected")),
            d.get("python", d.get("actual")),
            str(d.get("field", d.get("field_name", ""))),
            bool(match),
        )
        d["review_status"] = "Pending"

    decisions = {f'{d.get("record_id")}:{d.get("field")}': d for d in load_decisions()}
    for d in module_diffs:
        key = f'{d.get("id", d.get("record_id"))}:{d.get("field", d.get("field_name"))}'
        if key in decisions:
            d["review_status"] = decisions[key]["decision"]

    search = st.text_input("Search fields or record IDs", key="diff_search")
    c1, c2, c3 = st.columns(3)
    mismatch_filter = c1.segmented_control("Match status", ["All", "Mismatches", "Matches"], default="All")
    risk_filter = c2.selectbox("Risk category", ["All"] + sorted({str(d["risk_category"]) for d in module_diffs}))
    arms = ["All"] + sorted({str(d.get("arm", "NOT PROVIDED")) for d in module_diffs})
    arm_filter = c3.selectbox("Arm", arms)

    filtered = []
    for d in module_diffs:
        match = d.get("match")
        if isinstance(match, str):
            match = match.lower() == "true"
        if mismatch_filter == "Mismatches" and match:
            continue
        if mismatch_filter == "Matches" and not match:
            continue
        if risk_filter != "All" and d["risk_category"] != risk_filter:
            continue
        if arm_filter != "All" and str(d.get("arm", "NOT PROVIDED")) != arm_filter:
            continue
        searchable = " ".join(str(v) for v in d.values()).lower()
        if search.lower() not in searchable:
            continue
        filtered.append(d)

    df = to_diff_dataframe(filtered)
    st.dataframe(df, hide_index=True, height=360, alt="Field-level COBOL and Python comparison")
    if not filtered:
        st.info("No field-level rows match the current filters.")
        return

    st.subheader("Individual record inspection")
    choices = [
        f'{d.get("id", d.get("record_id", "UNKNOWN"))} | {d.get("field", d.get("field_name", "UNKNOWN"))}'
        for d in filtered
    ]
    choice = st.selectbox("Diff row", choices)
    selected = filtered[choices.index(choice)]
    c1, c2 = st.columns(2)
    c1.write(f"**COBOL expected:** {selected.get('cobol', selected.get('expected'))}")
    c2.write(f"**Python actual:** {selected.get('python', selected.get('actual'))}")
    st.write(f"**Risk:** {selected['risk_category']} ({selected['_severity']})")

    action = st.segmented_control("Decision", ["Accept", "Edit", "Reject"], default="Accept")
    explanation = st.text_area("Explanation", key=f"explanation_{choice}")
    corrected = None
    if action == "Edit":
        corrected = st.text_input("Corrected value")

    if st.button("Save decision", icon=":material/save:", type="primary", width="stretch"):
        try:
            entry = save_decision(
                record_id=selected.get("id", selected.get("record_id")),
                module=module,
                field=str(selected.get("field", selected.get("field_name"))),
                previous_value=selected.get("python", selected.get("actual")),
                corrected_value=corrected,
                decision=action.upper(),
                explanation=explanation,
            )
            st.success(f"{entry['decision']} decision saved.")
        except ValueError as exc:
            st.error(str(exc))
