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
    args = parser.parse_args(argv)

    arms = ["A", "B", "C"] if args.arm == "ALL" else [args.arm]
    results = []
    cbl = REPO_ROOT / "cobol" / f"{args.module}.cbl"
    for arm in arms:
        result = run_pipeline(cbl, arm=arm, run=args.run)
        if result["dry_run"]:
            print("DRY-RUN (no Gemini call): not a real result")
        results.append(result)
    print(json.dumps(results if args.arm == "ALL" else results[0], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
