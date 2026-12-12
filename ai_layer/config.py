"""Single source of configuration for the ParityGuard AI layer."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
AI_LAYER_DIR = Path(__file__).resolve().parent
PROMPTS_DIR = AI_LAYER_DIR / "prompts"
RESULTS_DIR = REPO_ROOT / "results" / "ai_layer"
CALL_LOG_PATH = RESULTS_DIR / "call_log.jsonl"

# Use one model for extraction, translation, and repair across every arm.
MODEL_EXTRACT: str = "gemini-3.5-flash-lite"
MODEL_MAIN: str = MODEL_EXTRACT
MODEL_FALLBACK: str = "gemini-3.1-flash-lite"

# Fair generation settings shared across Arms A, B, and C.
TEMPERATURE: float = 0.7
TOP_P: float = 0.95
MAX_OUTPUT_TOKENS: int = 8192
MAX_INPUT_TOKENS: int = 32768

# Experiment & budget controls.
RUNS_PER_ARM: int = 5
CALL_BUDGET: int = 120  # ~120 total: A=15, B=15, C<=90
MAX_REPAIRS: int = 3
MAX_RETRIES: int = 4
RETRY_BACKOFF: float = 2.0  # Base seconds for exponential backoff + jitter

# Verified from AI Studio, 12 Dec 2026 (Default Gemini Project).
LIMITS: dict[str, dict[str, int]] = {
    MODEL_MAIN: {"rpm": 15, "tpm": 250000, "rpd": 500},
    MODEL_FALLBACK: {"rpm": 15, "tpm": 250000, "rpd": 500},
}


def get_request_interval(model: str) -> float:
    """Derive minimum seconds between requests from the model's RPM limit."""
    entry = LIMITS.get(model) or {}
    rpm = entry.get("rpm", 15)
    if rpm <= 0:
        return 4.0
    return round(60.0 / float(rpm), 3)


REQUEST_INTERVAL: float = get_request_interval(MODEL_MAIN)
PROMPT_VERSION: str = "v1.0.0"

# Estimated pricing in INR per 1M tokens (estimates only; update from AI Studio billing).
PRICE_TABLE: dict[str, dict[str, float]] = {
    MODEL_MAIN: {"input_per_1m_inr": 6.5, "output_per_1m_inr": 26.0, "is_estimate": 1.0},
    MODEL_FALLBACK: {"input_per_1m_inr": 6.5, "output_per_1m_inr": 26.0, "is_estimate": 1.0},
}

GENERIC_PYTHON_ENTRYPOINT: str = "def run(inputs: dict[str, str]) -> dict[str, str]:"


def get_api_key() -> str:
    """Return GEMINI_API_KEY from environment or raise loudly if missing."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to your environment or .env file "
            "(never commit .env). Use --dry-run / FakeGeminiClient for offline runs."
        )
    return key


def validate_model_id(model: str) -> str:
    """Fail loudly if a model ID is unset or still a TODO placeholder."""
    cleaned = (model or "").strip()
    if not cleaned or cleaned.upper().startswith("TODO"):
        raise ValueError(
            f"Model ID {model!r} is unset or a TODO placeholder. "
            "Run `python scripts/list_models.py` and set MODEL_EXTRACT / MODEL_MAIN in ai_layer/config.py "
            "(or PARITYGUARD_MODEL_EXTRACT / PARITYGUARD_MODEL_MAIN)."
        )
    return cleaned
