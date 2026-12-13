from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "data" / "results"
SAMPLES_DIR = REPO_ROOT / "data" / "samples"
INPUTS_DIR = REPO_ROOT / "data" / "inputs"
COBOL_DIR = REPO_ROOT / "cobol"
WORK_DIR = REPO_ROOT / "data" / "work"
REVIEW_STORE = REPO_ROOT / "data" / "review_decisions.json"
REPORTS_DIR = REPO_ROOT / "reports"
AI_RESULTS_DIR = REPO_ROOT / "results" / "ai_layer"
EVIDENCE_DIR = REPO_ROOT / "docs" / "evidence"
MUTANT_STUDY_FILE = EVIDENCE_DIR / "mutant_study.json"
ORACLE_RISK_FILE = EVIDENCE_DIR / "oracle_risk.json"
BUDGET_FILE = AI_RESULTS_DIR / "budget.json"
SUPPORTED_MODULES = ("CBACT04C", "CBTRN02C", "CBTRN03C")
LIVE_URL = "https://parityguard.onrender.com"
REPO_URL = "https://github.com/sadiya7-ux/parityguard"
