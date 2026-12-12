"""End-to-end verification tests for ParityGuard COBOL oracle, generator, typed diff, mutants, and oracle risk."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cobol import compile_all, diff_outputs, run_cobol
from cobol.mutants import run_mutant_study
from cobol.oracle_risk import run_oracle_risk_check
from cobol.schemas import REPO_ROOT, SUPPORTED_MODULES
from cobol.verify import verify_python_file
from generator import generate_inputs


class TestParityGuardOracle(unittest.TestCase):
    def test_all_three_modules_compile(self) -> None:
        compiled = compile_all(force=False)
        for mod in SUPPORTED_MODULES:
            self.assertIn(mod, compiled)
            self.assertTrue(compiled[mod]["module"].exists())
            self.assertTrue(compiled[mod]["harness"].exists())

    def test_generator_determinism_and_splits(self) -> None:
        for mod in SUPPORTED_MODULES:
            path_str = generate_inputs(mod)
            p = REPO_ROOT / path_str
            lines = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(len(lines), 500)
            repair = [r for r in lines if r["split"] == "repair"]
            heldout = [r for r in lines if r["split"] == "heldout"]
            self.assertEqual(len(repair), 300)
            self.assertEqual(len(heldout), 200)
            # Every field value must be serialized as string (never float/int)
            for r in lines:
                for val in r["fields"].values():
                    self.assertIsInstance(val, str)

    def test_reference_baselines_100_percent_parity(self) -> None:
        ref_map = {
            "CBACT04C": "cobol/reference/cbact04c_ref.py",
            "CBTRN02C": "cobol/reference/cbtrn02c_ref.py",
            "CBTRN03C": "cobol/reference/cbtrn03c_ref.py",
        }
        for mod, ref_py in ref_map.items():
            for split in (None, "repair", "heldout"):
                rep = verify_python_file(mod, ref_py, record_split=split)
                self.assertTrue(rep["summary"]["parity"], f"{mod} ({split}) failed parity: {rep['summary']}")
                self.assertEqual(rep["summary"]["field_mismatches"], 0)
                if split is None:
                    self.assertEqual(rep["summary"]["repair_field_mismatches"], 0)
                    self.assertEqual(rep["summary"]["heldout_field_mismatches"], 0)

    def test_typed_diff_catches_arbitrary_buggy_python_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            buggy_py = p / "naive_cbact04c.py"
            buggy_py.write_text(
                "import json, sys\n"
                "from decimal import Decimal, ROUND_HALF_UP\n"
                "with open(sys.argv[1]) as fh:\n"
                "    for line in fh:\n"
                "        r = json.loads(line)\n"
                "        b = Decimal(r['fields']['TRAN-CAT-BAL'])\n"
                "        rt = Decimal(r['fields']['DIS-INT-RATE'])\n"
                "        val = ((b * rt) / Decimal(1200)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)\n"
                "        print(json.dumps({'id': r['id'], 'fields': {'WS-MONTHLY-INT': f'{val:.2f}'}, 'error': None}))\n",
                encoding="utf-8",
            )
            rep = verify_python_file("CBACT04C", buggy_py, python_out_path=p / "py_out.jsonl")
            self.assertFalse(rep["summary"]["parity"])
            mismatches = {d["id"]: d for d in rep["diffs"] if not d["match"]}
            # id=17: 0.075 -> COBOL 0.07 vs naive ROUND_HALF_UP 0.08
            self.assertIn(17, mismatches)
            self.assertEqual(mismatches[17]["cobol"], "0.07")
            self.assertEqual(mismatches[17]["python"], "0.08")
            # id=42: 1234567890.55 -> COBOL 234567890.55 vs naive 1234567890.55
            self.assertIn(42, mismatches)
            self.assertEqual(mismatches[42]["cobol"], "234567890.55")
            self.assertEqual(mismatches[42]["python"], "1234567890.55")

    def test_typed_diff_rejects_float_json_and_missing_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            c_out = p / "CBACT04C_cobol_out.jsonl"
            p_out = p / "CBACT04C_python_out.jsonl"
            c_out.write_text(
                '{"id":1,"fields":{"WS-MONTHLY-INT":"0.07"},"error":null}\n'
                '{"id":2,"fields":{"WS-MONTHLY-INT":"0.00"},"error":null}\n',
                encoding="utf-8",
            )
            p_out.write_text(
                '{"id":1,"fields":{"WS-MONTHLY-INT":0.07},"error":null}\n'
                '{"id":2,"fields":{"WS-MONTHLY-INT":"-0.00"},"error":null}\n',
                encoding="utf-8",
            )
            diffs = diff_outputs(str(c_out), str(p_out))
            self.assertEqual(len(diffs), 2)
            self.assertFalse(diffs[0]["match"])  # non-string float rejected per CONTRACT.md
            self.assertFalse(diffs[1]["match"])  # -0.00 vs 0.00 sign mismatch

    def test_mutant_study_and_oracle_risk(self) -> None:
        study = run_mutant_study()
        self.assertEqual(study["total_mutants"], 20)
        self.assertGreaterEqual(study["caught_count"], 18)
        self.assertIn("of 20 caught", study["summary_text"])

        risk = run_oracle_risk_check()
        self.assertEqual(risk["total_cases"], 10)
        self.assertGreaterEqual(risk["agrees_std_ibm"], 1)
        self.assertGreaterEqual(risk["disagrees_std_ibm"], 1)

    def test_saved_evidence_reports_present_and_valid(self) -> None:
        mutant_json = REPO_ROOT / "docs" / "evidence" / "mutant_study.json"
        oracle_json = REPO_ROOT / "docs" / "evidence" / "oracle_risk.json"
        oracle_md = REPO_ROOT / "docs" / "evidence" / "oracle_risk.md"

        self.assertTrue(mutant_json.is_file())
        self.assertTrue(oracle_json.is_file())
        self.assertTrue(oracle_md.is_file())

        m_data = json.loads(mutant_json.read_text(encoding="utf-8"))
        self.assertEqual(m_data["total_mutants"], 20)
        self.assertEqual(len(m_data["mutants"]), 20)
        self.assertRegex(m_data["summary_text"], r"^\d+ of 20 caught$")

        o_data = json.loads(oracle_json.read_text(encoding="utf-8"))
        self.assertEqual(o_data["total_cases"], 10)
        self.assertEqual(len(o_data["cases"]), 10)
        for case in o_data["cases"]:
            if not case["agrees_std_ibm"]:
                self.assertTrue(case["disagreement_note"].strip())

        md_text = oracle_md.read_text(encoding="utf-8")
        for idx in range(1, 11):
            self.assertIn(f"OR{idx:02d}", md_text)
        self.assertIn("DISAGREE", md_text)


if __name__ == "__main__":
    unittest.main()
