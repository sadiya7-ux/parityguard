from __future__ import annotations

import contextlib
import io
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
        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp)
            client = FakeGeminiClient(
                responses=[rules, ref_code],
                log_path=temp_root / "fake_calls.jsonl",
            )
            legacy_path = temp_root / "results" / "CBACT04C_C_run1.json"
            legacy_path.parent.mkdir(parents=True, exist_ok=True)
            legacy_path.write_text('{"prompt_version":"v1"}\n', encoding="utf-8")
            result = run_pipeline(
                REPO_ROOT / "cobol" / "CBACT04C.cbl",
                arm="C",
                run=1,
                client=client,
                results_dir=temp_root / "results",
                work_dir=temp_root / "work",
            )
            self.assertIn(result["status"], {"DRY_RUN_PARITY", "DRY_RUN_UNVERIFIED"})
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["client"], "fake")
            self.assertEqual(result["verifier_mode"], "fixture")
            self.assertNotEqual(result["status"], "VERIFIED")
            self.assertGreater(result["tokens_in"], 0)
            self.assertEqual(result["gemini_calls"], 0)
            path = temp_root / "results" / "CBACT04C_C_v2_run1.json"
            self.assertTrue(path.is_file())
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["module"], "CBACT04C")
            self.assertEqual(saved["status"], result["status"])
            self.assertEqual(saved["prompt_version"], "v2")
            self.assertEqual(saved["field_diffs"], result["field_diffs"])
            self.assertEqual(json.loads(legacy_path.read_text(encoding="utf-8"))["prompt_version"], "v1")

    def test_run_eval_live_passes_run_call_cap(self) -> None:
        import run_eval

        with (
            patch("run_eval.run_pipeline", return_value={"dry_run": False}) as run_pipeline,
            patch("ai_layer.budget.BudgetTracker") as budget_tracker,
            patch("ai_layer.gemini_client.GeminiClient") as gemini_client,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            exit_code = run_eval.main(
                ["--module", "CBACT04C", "--arm", "C", "--live", "--max-calls", "8"]
            )

        self.assertEqual(exit_code, 0)
        budget_tracker.assert_called_once_with(run_call_cap=8)
        gemini_client.assert_called_once_with()
        self.assertIs(run_pipeline.call_args.kwargs["client"], gemini_client.return_value)
        self.assertIs(run_pipeline.call_args.kwargs["budget_tracker"], budget_tracker.return_value)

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
