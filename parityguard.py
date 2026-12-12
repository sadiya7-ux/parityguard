"""Root CLI entry point: python3 -m parityguard run <COBOL_FILE>."""

from __future__ import annotations

import argparse
import json

from pipeline.orchestrator import run_pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parityguard")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Verify a COBOL module")
    run.add_argument("cbl", help="Path to a COBOL source file")
    run.add_argument("--arm", choices=["A", "B", "C"], default="C")
    run.add_argument("--run", type=int, default=1)
    args = parser.parse_args(argv)
    if args.command == "run":
        result = run_pipeline(args.cbl, arm=args.arm, run=args.run)
        if result["dry_run"]:
            print("DRY-RUN (no Gemini call): not a real result")
        print(json.dumps(result, separators=(",", ":")))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
