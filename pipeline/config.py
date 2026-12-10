import os
from dotenv import load_dotenv

load_dotenv()

MODULES = ["CBACT04C", "CBTRN02C", "CBTRN03C"]
MAX_REPAIRS = 3
N_REPAIR_RECORDS = 300
N_HELDOUT_RECORDS = 200
RUNS_PER_ARM = 5
TEMPERATURE = 0.7
SANDBOX_TIMEOUT_SEC = 30
RESULTS_DIR = "data/results"
WORK_DIR = "data/work"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")