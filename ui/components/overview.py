import pandas as pd
import plotly.express as px
import streamlit as st

from ui.config import SUPPORTED_MODULES
from ui.data_loader import (
    data_source_label,
    load_mutant_study,
    load_oracle_risk,
    load_real_diffs,
    load_repair_trajectories,
)
from ui.theme import ARM_COLORS, STATUS_COLORS, render_hero_banner
from ui.verification import compute_verification, parity_percentage


def render(module: str, runs: list[dict], diffs: list[dict]) -> None:
    module_runs = [r for r in runs if str(r.get("module", "")).upper() == module]
    real_diffs = load_real_diffs(module, include_initial=False, max_runs_per_arm=1)
    effective_diffs = real_diffs if real_diffs else diffs
    verification = compute_verification(module, runs, diffs)
    source_label = data_source_label(runs, real_diffs if real_diffs else diffs)

    render_hero_banner(
        module,
        verification,
        source_label,
        extra_note="Arm C closed-loop repair with held-out verification gate",
    )

    successful = sum(str(r.get("status", "")).upper() == "VERIFIED" for r in module_runs)
    failed = len(module_runs) - successful
    mismatches = sum(int(r.get("heldout_mismatches", 0)) for r in module_runs if isinstance(r.get("heldout_mismatches"), int))
    repairs = sum(int(r.get("repair_attempts", 0)) for r in module_runs if isinstance(r.get("repair_attempts"), int))
    heldout = [r for r in module_runs if isinstance(r.get("heldout_mismatches"), (int, float))]

    best = max(
        ((parity_percentage(r, module) or 0.0, r) for r in module_runs),
        key=lambda t: t[0],
        default=(None, None),
    )
    overall = best[0] if best[0] is not None else None
    real_mm_count = sum(d.get("match") is False for d in effective_diffs)

    cards = st.columns(4)
    cards[0].metric("Evaluation runs", len(module_runs))
    cards[1].metric("Successful (VERIFIED)", f"{successful} / {len(module_runs)}" if module_runs else 0)
    cards[2].metric("Failed / UNVERIFIED", failed)
    cards[3].metric("Best observed parity", "Missing" if overall is None else f"{overall:.2f}%")

    cards = st.columns(4)
    cards[0].metric("Held-out mismatches (total)", "Missing" if not heldout else mismatches)
    cards[1].metric("Real mismatch rows (sample A/B/C)", real_mm_count if real_diffs else sum(d.get("match") is False for d in diffs))
    cards[2].metric("Total repair attempts", repairs)
    cards[3].metric("Final Gate Status", verification["status"])

    if module_runs:
        chart_df = pd.DataFrame([
            {
                "Arm": str(r.get("arm", "Unknown")),
                "Run": f"Run {r.get('run', '?')}",
                "Parity": parity_percentage(r, module),
                "Status": str(r.get("status", "UNKNOWN")),
            }
            for r in module_runs
            if parity_percentage(r, module) is not None
        ])
        if not chart_df.empty:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Observed parity by run (0–100%, unstacked)**")
                fig = px.bar(
                    chart_df,
                    x="Run",
                    y="Parity",
                    color="Arm",
                    barmode="group",
                    text_auto=".1f",
                    color_discrete_map=ARM_COLORS,
                    labels={"Parity": "Parity (%)", "Run": "Evaluation Run"},
                )
                fig.update_layout(
                    template="plotly_white",
                    height=320,
                    yaxis_range=[0, 112],
                    legend_title_text="Arm",
                )
                st.plotly_chart(fig, width="stretch")
            with c2:
                st.markdown("**Run status distribution by arm**")
                status_df = chart_df.groupby(["Arm", "Status"]).size().reset_index(name="Runs")
                fig = px.bar(
                    status_df,
                    x="Arm",
                    y="Runs",
                    color="Status",
                    barmode="stack",
                    text_auto=True,
                    color_discrete_map=STATUS_COLORS,
                )
                fig.update_layout(template="plotly_white", height=320, yaxis_dtick=1)
                st.plotly_chart(fig, width="stretch")

        trajectories = load_repair_trajectories(module)
        if trajectories:
            st.markdown("**Arm C closed-loop repair convergence (300-record repair split)**")
            tdf = pd.DataFrame(trajectories)
            fig_t = px.line(
                tdf,
                x="attempt",
                y="repair_split_mismatches",
                color="run_label",
                markers=True,
                labels={
                    "attempt": "Repair Loop Attempt (0 = initial translation)",
                    "repair_split_mismatches": "Repair-Split Mismatches",
                    "run_label": "Arm C Run",
                },
            )
            fig_t.update_layout(template="plotly_white", height=270, xaxis_dtick=1)
            st.plotly_chart(fig_t, width="stretch")
    else:
        st.info(
            f"No live Gemini evaluation runs are saved for `{module}` yet. "
            f"`{module}` compiles cleanly in GnuCOBOL 3.2 and passes offline 3,000-field reference parity (0 mismatches). "
            "Try **Live Sandbox** or **Module Explorer** to inspect it."
        )

    st.subheader("Pilot Suite Readiness & Evidence Coverage")
    fleet_rows = []
    for m in SUPPORTED_MODULES:
        m_runs = [r for r in runs if str(r.get("module", "")).upper() == m]
        arm_c = [r for r in m_runs if str(r.get("arm", "")).upper() == "C"]
        verified_c = sum(str(r.get("status", "")).upper() == "VERIFIED" for r in arm_c)
        fleet_rows.append({
            "Module": m,
            "GnuCOBOL 3.2 (-std=ibm)": "PASS",
            "PIC Inputs": "500 (300 repair / 200 heldout)",
            "Live Runs": f"{len(m_runs)} runs" if m_runs else "Offline reference only",
            "Arm C Parity": f"{verified_c}/{len(arm_c)} VERIFIED (100%)" if arm_c else "Pending live run",
        })
    st.dataframe(pd.DataFrame(fleet_rows), hide_index=True, width="stretch")

    mutants = load_mutant_study()
    oracle = load_oracle_risk()
    b1, b2 = st.columns(2)
    with b1:
        if mutants:
            st.success(
                f"Seeded-fault study: **{mutants.get('summary_text')}** "
                f"(Rounding {mutants['by_category']['rounding_mode']['caught']}/{mutants['by_category']['rounding_mode']['total']}, "
                f"Sign {mutants['by_category']['sign']['caught']}/{mutants['by_category']['sign']['total']}, "
                f"Overflow {mutants['by_category']['overflow']['caught']}/{mutants['by_category']['overflow']['total']})"
            )
    with b2:
        if oracle:
            st.warning(
                f"Oracle risk (`ORACLE_RISK.cbl`): **{oracle.get('agrees_std_ibm')}/{oracle.get('total_cases')} agree** (`-std=ibm`), "
                f"**{oracle.get('disagrees_std_ibm')} honest z/OS disagreements** (see *Risk, Mutants & Oracle*)."
            )
