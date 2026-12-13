import streamlit as st

from ui.data_loader import load_real_diffs, to_diff_dataframe
from ui.review_store import load_decisions, save_decision
from ui.verification import risk_category


def render(module: str, diffs: list[dict]) -> None:
    load_all_runs = st.toggle("Load all 5 runs per arm (up to 10k rows)", value=False, key=f"diff_all_runs_{module}")
    real_diffs = load_real_diffs(module, include_initial=True, max_runs_per_arm=None if load_all_runs else 1)
    source_options = []
    if real_diffs:
        source_options.append(f"Real Arm Diffs ({len(real_diffs)} rows)")
    source_options.append(f"Sample Diffs ({len([d for d in diffs if str(d.get('module', module)).upper() == module])} rows)")

    if len(source_options) > 1:
        chosen_src = st.radio("Diff Dataset", source_options, horizontal=True, key=f"diff_src_{module}")
        use_real = chosen_src.startswith("Real Arm Diffs")
    else:
        use_real = bool(real_diffs)

    raw_rows = real_diffs if use_real else diffs
    module_diffs = [dict(d) for d in raw_rows if str(d.get("module", module)).upper() == module]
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

    decisions = {f'{d.get("record_id")}:{d.get("field")}': d for d in load_decisions() if d.get("module") == module}
    for d in module_diffs:
        key = f'{d.get("id", d.get("record_id"))}:{d.get("field", d.get("field_name"))}'
        if key in decisions:
            d["review_status"] = decisions[key]["decision"]

    search = st.text_input("Search fields, input values, or record IDs", key=f"diff_search_{module}")
    c1, c2, c3, c4, c5 = st.columns(5)
    mismatch_filter = c1.segmented_control(
        "Match status",
        ["All", "Mismatches", "Matches"],
        default="Mismatches" if any(d.get("match") is False for d in module_diffs) else "All",
        key=f"diff_match_{module}",
    )
    risk_filter = c2.selectbox("Risk category", ["All"] + sorted({str(d["risk_category"]) for d in module_diffs}), key=f"diff_risk_{module}")
    arm_filter = c3.selectbox("Arm", ["All"] + sorted({str(d.get("arm", "NOT PROVIDED")) for d in module_diffs}), key=f"diff_arm_{module}")
    stage_filter = c4.selectbox("Stage", ["All"] + sorted({str(d.get("stage", "-")) for d in module_diffs}), key=f"diff_stage_{module}")
    split_filter = c5.selectbox("Split", ["All"] + sorted({str(d.get("split", "-")) for d in module_diffs}), key=f"diff_split_{module}")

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
        if stage_filter != "All" and str(d.get("stage", "-")) != stage_filter:
            continue
        if split_filter != "All" and str(d.get("split", "-")) != split_filter:
            continue
        searchable = " ".join(str(v) for v in d.values()).lower()
        if search.lower() not in searchable:
            continue
        filtered.append(d)

    m1, m2, m3 = st.columns(3)
    m1.metric("Visible rows", len(filtered))
    m2.metric("Visible mismatches", sum(not bool(d.get("_match", d.get("match"))) for d in filtered))
    m3.metric("Reviewed decisions saved", len(decisions))

    df = to_diff_dataframe(filtered)
    st.dataframe(df, hide_index=True, height=340, width="stretch")
    if not filtered:
        st.info("No field-level rows match the current filters.")
        return

    st.subheader("Individual record inspection & sign-off")
    choices = [
        f"Arm {d.get('arm', '?')} Run {d.get('run', '-')} ({d.get('stage', '-')}) | ID {d.get('id', d.get('record_id', '?'))} | {d.get('field', d.get('field_name', '?'))}"
        for d in filtered[:500]
    ]
    choice = st.selectbox("Select diff row (first 500 filtered shown)", choices, key=f"diff_row_{module}")
    selected = filtered[choices.index(choice)]

    c1, c2, c3 = st.columns(3)
    c1.info(f"**COBOL expected:** `{selected.get('cobol', selected.get('expected'))}`")
    if selected.get("match"):
        c2.success(f"**Python actual:** `{selected.get('python', selected.get('actual'))}`")
    else:
        c2.error(f"**Python actual:** `{selected.get('python', selected.get('actual'))}`")
    c3.warning(f"**Risk:** {selected['risk_category']} (`{selected['_severity']}`) · **Split:** `{selected.get('split', '-')}`")

    if selected.get("input_snapshot"):
        with st.expander("Generated test input snapshot for this record", expanded=True):
            st.json(selected["input_snapshot"])

    action = st.segmented_control("Decision", ["Accept", "Edit", "Reject"], default="Accept", key=f"decision_act_{module}")
    explanation = st.text_area("Explanation (required for Edit / Reject)", key=f"explanation_{choice}")
    corrected = None
    if action == "Edit":
        corrected = st.text_input("Corrected value", key=f"corrected_{choice}")

    if st.button("Save decision", icon=":material/save:", type="primary", width="stretch", key=f"save_btn_{module}"):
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
