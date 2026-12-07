"""List available Gemini model IDs via the official google-genai SDK."""

from __future__ import annotations

import os
from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GEMINI_API_KEY is not set in environment or .env.")
        return 1

    from google import genai

    client = genai.Client(api_key=api_key)
    for model in client.models.list():
        name = getattr(model, "name", "")
        display = getattr(model, "display_name", "")
        methods = getattr(model, "supported_generation_methods", None) or []
        print(f"{name}\t({display})\tmethods={methods}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
