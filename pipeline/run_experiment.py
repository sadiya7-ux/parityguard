import argparse

from ai_layer.experiments import run_experiments
from pipeline.docker_verifier import docker_verify


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--input", default="cobol/")
    p.add_argument("--module", default=None)
    p.add_argument("--arm", choices=["A", "B", "C", "ALL"], default="ALL")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--yes", action="store_true")
    a = p.parse_args()
    run_experiments(
        a.input, module=a.module, arm=a.arm, runs=a.runs,
        dry_run=a.dry_run, smoke=a.smoke, resume=a.resume, yes=a.yes,
        verifier=None if a.dry_run else docker_verify,
    )


if __name__ == "__main__":
    main()
