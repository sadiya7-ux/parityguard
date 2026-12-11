from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


def generate_pdf_report(
    module: str,
    runs: list[dict[str, Any]],
    diffs: list[dict[str, Any]],
    verification: dict[str, Any],
    decisions: list[dict[str, Any]],
    output: Path,
) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output),
        pagesize=A4,
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"ParityGuard Evidence Report - {module}",
    )
    styles = getSampleStyleSheet()
    title = ParagraphStyle("Title", parent=styles["Title"], alignment=TA_CENTER, textColor=colors.HexColor("#0F172A"))
    small = ParagraphStyle("Small", parent=styles["BodyText"], fontSize=7.5, leading=9)
    sample = verification.get("real") is False

    story = [
        Paragraph("PARITYGUARD", title),
        Paragraph("COBOL to Python Verification Platform", styles["Heading2"]),
        Spacer(1, 3 * mm),
        Paragraph(
            "SAMPLE - NOT REAL EVALUATION RESULTS" if sample else "REAL EVALUATION DATA",
            ParagraphStyle(
                "Watermark",
                parent=styles["Heading3"],
                alignment=TA_CENTER,
                textColor=colors.red if sample else colors.green,
            ),
        ),
        Spacer(1, 2 * mm),
        Table([
            ["Module", module],
            ["Evaluation date", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")],
            ["Evaluation status", verification["status"]],
            ["Source", "SAMPLE - NOT REAL EVALUATION RESULTS" if sample else "Real evaluation data"],
        ], colWidths=[42 * mm, 125 * mm], style=TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E2E8F0")),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#94A3B8")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ])),
        Spacer(1, 3 * mm),
        Paragraph("A/B/C comparison", styles["Heading3"]),
    ]

    arm_rows = [["Arm", "Parity", "Time (s)", "Tokens", "Cost", "Mismatches", "Manual fixes", "Repairs", "Failures"]]
    for arm in ("A", "B", "C"):
        arm_runs = [r for r in runs if str(r.get("arm", "")).upper() == arm]
        if not arm_runs:
            arm_rows.append([arm, "Missing", "Missing", "Missing", "Missing", "Missing", "Missing", "Missing", "Missing"])
            continue
        vals = arm_runs
        parity_values = []
        for r in vals:
            repair = r.get("repair_set_mismatches")
            heldout = r.get("heldout_mismatches")
            if isinstance(repair, (int, float)) and isinstance(heldout, (int, float)):
                parity_values.append(max(0.0, (500 - float(repair) - float(heldout)) / 500 * 100))
        def avg(key: str) -> str:
            present = [float(r[key]) for r in vals if isinstance(r.get(key), (int, float))]
            if not present:
                return "Missing"
            value = sum(present) / len(present)
            if value.is_integer():
                return str(int(value))
            return f"{value:.2f}".rstrip("0").rstrip(".")
        def mismatch() -> str:
            present = [
                int(r["heldout_mismatches"]) for r in vals
                if isinstance(r.get("heldout_mismatches"), (int, float))
            ]
            return str(sum(present)) if present else "Missing"
        repairs = avg("repair_attempts")
        repairs = repairs if repairs != "Missing" else "Missing"
        arm_rows.append([
            arm,
            f"{sum(parity_values) / len(parity_values):.2f}%" if parity_values else "Missing",
            avg("seconds"),
            f"{avg('tokens_in')}+{avg('tokens_out')}",
            avg("cost_inr"),
            mismatch(),
            avg("manual_fixes"),
            repairs,
            str(sum(1 for r in vals if str(r.get("status", "")).upper() == "UNVERIFIED")),
        ])
    arm_table = Table(arm_rows, repeatRows=1, colWidths=[9 * mm, 18 * mm, 16 * mm, 23 * mm, 14 * mm, 19 * mm, 22 * mm, 19 * mm, 17 * mm])
    arm_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 6.5),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#94A3B8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(arm_table)
    story.append(Spacer(1, 2 * mm))

    mismatch_rows = [d for d in diffs if d.get("match") is False]
    module_decisions = [d for d in decisions if d.get("module") == module]
    heldout = []
    for r in runs:
        if isinstance(r.get("heldout_mismatches"), (int, float)):
            heldout.append(str(r.get("heldout_mismatches")))
    story.extend([
        Paragraph("Parity and evidence summary", styles["Heading3"]),
        Paragraph(
            f"Held-out mismatches: {', '.join(heldout) if heldout else 'Missing'}; "
            f"field mismatch rows: {len(mismatch_rows)}; "
            f"manual decisions: {len(module_decisions)}.",
            small,
        ),
        Paragraph("Mismatch and risk summary", styles["Heading3"]),
        Paragraph(
            "No risk category is claimed without a mismatching field value. "
            "Missing field-level evidence is reported explicitly.",
            small,
        ),
        Paragraph("Traceability summary", styles["Heading3"]),
        Paragraph(
            "Chain: COBOL source line -> extracted rule -> test case -> COBOL expected -> "
            "Python actual -> field-level diff -> reviewer decision.",
            small,
        ),
        Spacer(1, 3 * mm),
        Table([
            ["FINAL STATUS", verification["status"]],
            ["Gate reason", verification["reason"]],
        ], colWidths=[42 * mm, 125 * mm], style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCFCE7") if verification["status"] == "VERIFIED" else colors.HexColor("#FEE2E2")),
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#64748B")),
        ])),
    ])
    doc.build(story)
    return output
