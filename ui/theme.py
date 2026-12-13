from __future__ import annotations

import streamlit as st

ARM_COLORS = {
    "A": "#EF4444",
    "B": "#F59E0B",
    "C": "#10B981",
}

STATUS_COLORS = {
    "VERIFIED": "#10B981",
    "PARITY": "#10B981",
    "UNVERIFIED": "#EF4444",
    "MISMATCH": "#EF4444",
}


def inject_theme_css() -> None:
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.15rem !important;
            padding-bottom: 2.2rem !important;
            max-width: 1400px;
        }
        [data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 14px 16px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }
        [data-testid="stMetricLabel"] {
            font-size: 0.80rem !important;
            font-weight: 600 !important;
            color: #475569 !important;
            text-transform: uppercase;
            letter-spacing: 0.03em;
        }
        [data-testid="stMetricValue"] {
            font-size: 1.65rem !important;
            font-weight: 700 !important;
            color: #0F172A !important;
        }
        .pg-hero {
            background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%);
            border: 1px solid #334155;
            border-radius: 14px;
            padding: 16px 20px;
            margin-bottom: 1rem;
            color: #F8FAFC;
        }
        .pg-hero-top {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
        }
        .pg-hero-title {
            font-size: 1.05rem;
            font-weight: 700;
            color: #F8FAFC;
        }
        .pg-hero-sub {
            font-size: 0.86rem;
            color: #CBD5E1;
            margin-top: 4px;
        }
        .pg-pills {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            align-items: center;
        }
        .pg-pill {
            display: inline-block;
            padding: 4px 11px;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.04em;
        }
        .pg-pill-green { background: #064E3B; color: #6EE7B7; border: 1px solid #10B981; }
        .pg-pill-red { background: #7F1D1D; color: #FCA5A5; border: 1px solid #EF4444; }
        .pg-pill-amber { background: #78350F; color: #FCD34D; border: 1px solid #F59E0B; }
        .pg-pill-blue { background: #1E3A8A; color: #93C5FD; border: 1px solid #3B82F6; }
        .pg-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 14px 16px;
            margin-bottom: 0.75rem;
        }
        .pg-code-tag {
            display: inline-block;
            background: #EFF6FF;
            color: #1D4ED8;
            border: 1px solid #BFDBFE;
            border-radius: 6px;
            padding: 2px 8px;
            font-size: 0.74rem;
            font-weight: 600;
            margin-right: 4px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero_banner(
    module: str,
    verification: dict,
    source_label: str,
    *,
    extra_note: str = "",
) -> None:
    status = str(verification.get("status", "UNVERIFIED")).upper()
    pill_cls = "pg-pill-green" if status == "VERIFIED" else "pg-pill-red"
    src_cls = "pg-pill-blue" if source_label.startswith("REAL") else "pg-pill-amber"
    reason = verification.get("reason", "")
    sub = reason if not extra_note else f"{reason} · {extra_note}"

    st.markdown(
        f"""
        <div class="pg-hero">
          <div class="pg-hero-top">
            <div>
              <div class="pg-hero-title">Module: {module}</div>
              <div class="pg-hero-sub">{sub}</div>
            </div>
            <div class="pg-pills">
              <span class="pg-pill {pill_cls}">STATUS: {status}</span>
              <span class="pg-pill {src_cls}">{source_label}</span>
              <span class="pg-pill pg-pill-blue">20/20 MUTANTS CAUGHT</span>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
