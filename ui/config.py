from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "data" / "results"
SAMPLES_DIR = REPO_ROOT / "data" / "samples"
INPUTS_DIR = REPO_ROOT / "data" / "inputs"
COBOL_DIR = REPO_ROOT / "cobol"
WORK_DIR = REPO_ROOT / "data" / "work"
REVIEW_STORE = REPO_ROOT / "data" / "review_decisions.json"
REPORTS_DIR = REPO_ROOT / "reports"
SUPPORTED_MODULES = ("CBACT04C", "CBTRN02C", "CBTRN03C")
