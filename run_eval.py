"""Thin evaluator entry point using the shared pipeline."""

from __future__ import annotations

import argparse
import json

from cobol.schemas import REPO_ROOT, SUPPORTED_MODULES
from pipeline.orchestrator import run_pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ParityGuard module evaluation")
    parser.add_argument("--module", required=True, choices=SUPPORTED_MODULES)
    parser.add_argument("--arm", choices=["A", "B", "C", "ALL"], default="C")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--live", action="store_true", help="Use Gemini instead of the offline reference path")
    parser.add_argument("--max-calls", type=int, help="Per-invocation cap on real Gemini API attempts")
    args = parser.parse_args(argv)

    if args.max_calls is not None and not args.live:
        parser.error("--max-calls requires --live.")
    if args.max_calls is not None and args.max_calls < 0:
        parser.error("--max-calls must be non-negative.")

    client = None
    budget_tracker = None
    if args.live:
        from ai_layer.budget import BudgetTracker
        from ai_layer.gemini_client import GeminiClient

        client = GeminiClient()
        budget_tracker = BudgetTracker(run_call_cap=args.max_calls)

    arms = ["A", "B", "C"] if args.arm == "ALL" else [args.arm]
    results = []
    cbl = REPO_ROOT / "cobol" / f"{args.module}.cbl"
    for arm in arms:
        result = run_pipeline(
            cbl,
            arm=arm,
            run=args.run,
            client=client,
            budget_tracker=budget_tracker,
        )
        if result["dry_run"]:
            print("DRY-RUN (no Gemini call): not a real result")
        results.append(result)
    print(json.dumps(results if args.arm == "ALL" else results[0], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
