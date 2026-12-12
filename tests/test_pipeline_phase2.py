from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_layer.gemini_client import FakeGeminiClient
from cobol.compiler import module_ext
from cobol.schemas import REPO_ROOT
from pipeline.orchestrator import run_pipeline, status_for_result
from pipeline.sandbox import run_python


class PipelinePhase2Tests(unittest.TestCase):
    def test_module_ext_darwin(self) -> None:
        with patch("cobol.compiler.platform.system", return_value="Darwin"):
            self.assertEqual(module_ext(), ".dylib")

    def test_run_python_reference_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.jsonl"
            ok, error = run_python(
                REPO_ROOT / "cobol" / "reference" / "cbact04c_ref.py",
                REPO_ROOT / "data" / "inputs" / "CBACT04C.jsonl",
                out,
            )
            self.assertTrue(ok)
            self.assertIsNone(error)
            first = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(set(first), {"id", "fields", "error"})

    def test_fake_client_orchestrator_writes_contract_result(self) -> None:
        rules = json.dumps({
            "module_name": "CBACT04C",
            "rules": [{
                "rule_id": "R001",
                "description": "Monthly interest",
                "cobol_file": "CBACT04C.cbl",
                "line_start": 244,
                "line_end": 244,
                "paragraph_or_section": "1050-UPDATE-ACCOUNT",
                "fields": [{"name": "WS-MONTHLY-INT", "pic": "PIC S9(09)V99"}],
                "risk_flags": ["COMPUTE_NO_ROUNDED"],
            }],
        })
        ref_code = (
            "from decimal import Decimal, ROUND_DOWN\n"
            "def run(inputs: dict[str, str]) -> dict[str, str]:\n"
            "    b=Decimal(inputs['TRAN-CAT-BAL']); r=Decimal(inputs.get('DIS-INT-RATE', inputs.get('RATE','0')))\n"
            "    q=(((b*r)/Decimal(1200)).quantize(Decimal('0.01'), rounding=ROUND_DOWN))\n"
            "    return {'WS-MONTHLY-INT': f'{q:.2f}'}\n"
        )
        client = FakeGeminiClient(responses=[rules, ref_code])
        result = run_pipeline(
            REPO_ROOT / "cobol" / "CBACT04C.cbl",
            arm="C",
            run=1,
            client=client,
        )
        self.assertIn(result["status"], {"DRY_RUN_PARITY", "DRY_RUN_UNVERIFIED"})
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["client"], "fake")
        self.assertEqual(result["verifier_mode"], "fixture")
        self.assertNotEqual(result["status"], "VERIFIED")
        path = REPO_ROOT / "data" / "results" / "CBACT04C_C_run1.json"
        self.assertTrue(path.is_file())
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["module"], "CBACT04C")
        self.assertEqual(saved["status"], result["status"])

    def test_real_gemini_real_verifier_passing_heldout_can_verify(self) -> None:
        status, reason = status_for_result(
            dry_run=False,
            client="gemini",
            gemini_calls=6,
            verifier_mode="real",
            execution_ok=True,
            summary={
                "parity": True,
                "heldout_field_mismatches": 0,
                "repair_field_mismatches": 0,
            },
        )
        self.assertEqual(status, "VERIFIED")
        self.assertEqual(reason, "heldout_pass")


if __name__ == "__main__":
    unittest.main()
