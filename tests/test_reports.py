from pathlib import Path

from ui.reports.pdf_generator import generate_pdf_report


def test_pdf_report_generation(tmp_path: Path) -> None:
    output = tmp_path / "CBACT04C_report.pdf"
    verification = {"status": "UNVERIFIED", "reason": "Data is sample evidence", "real": False}
    generate_pdf_report(
        "CBACT04C",
        [{"module": "CBACT04C", "arm": "C", "status": "VERIFIED",
          "heldout_mismatches": 0, "repair_attempts": 2,
          "seconds": 312.4, "tokens_in": 41000, "tokens_out": 9000,
          "cost_inr": 0.0, "manual_fixes": 0}],
        [{"module": "CBACT04C", "id": 17, "field": "WS-MONTHLY-INT",
          "cobol": "0.07", "python": "0.08", "match": False}],
        verification,
        [],
        output,
    )
    assert output.exists()
    assert output.stat().st_size > 500
    try:
        from pypdf import PdfReader
    except ImportError:
        return
    reader = PdfReader(str(output))
    assert len(reader.pages) == 1
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "PARITYGUARD" in text
    assert "SAMPLE - NOT REAL EVALUATION RESULTS" in text
    assert "UNVERIFIED" in text
    assert "Missing" in text
