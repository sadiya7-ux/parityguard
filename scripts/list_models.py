"""List available Gemini model IDs via the official google-genai SDK."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GEMINI_API_KEY is not set in environment or .env.")
        return 1

    repo_root = str(Path(__file__).resolve().parent.parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    from ai_layer.model_registry import generate_content_model_ids
    from google import genai

    client = genai.Client(api_key=api_key)
    models = list(client.models.list())
    supported_ids = generate_content_model_ids(models)
    for model in models:
        name = getattr(model, "name", "")
        model_id = str(name).removeprefix("models/")
        if model_id not in supported_ids:
            continue
        display = getattr(model, "display_name", "")
        actions = getattr(model, "supported_actions", None)
        if actions is None:
            actions = getattr(model, "supported_generation_methods", None)
        print(f"{name}\t({display})\tsupported_methods={actions}")
    if not supported_ids:
        print("No models reporting generateContent support were returned.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
