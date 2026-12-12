"""GnuCOBOL compilation helper for CardDemo modules and ParityGuard harnesses."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

from cobol.schemas import BIN_DIR, COBOL_DIR, COPYBOOK_DIR, HARNESS_DIR, SUPPORTED_MODULES


def module_ext() -> str:
    """Return GnuCOBOL loadable module extension for the current OS."""
    system = platform.system()
    if system == "Windows":
        return ".dll"
    if system == "Darwin":
        return ".dylib"
    return ".so"


def exe_ext() -> str:
    """Return executable extension for the current OS."""
    return ".exe" if platform.system() == "Windows" else ""


def find_cobc() -> str:
    """Locate cobc executable on PATH or fail loudly with installation hint."""
    cobc_path = shutil.which("cobc")
    if cobc_path:
        return cobc_path
    raise RuntimeError(
        "GnuCOBOL compiler 'cobc' not found on PATH. Install GnuCOBOL 3.2+ and ensure cobc is on PATH."
    )


def _needs_rebuild(target: Path, sources: list[Path]) -> bool:
    if not target.exists():
        return True
    target_mtime = target.stat().st_mtime
    return any(src.stat().st_mtime > target_mtime for src in sources if src.exists())


def compile_module(module: str, force: bool = False) -> dict[str, Path]:
    """Compile the unmodified CardDemo COBOL module, CEE3ABD stub, and batch harness."""
    mod = module.strip().upper()
    if mod not in SUPPORTED_MODULES:
        raise ValueError(f"Unsupported module: {module}")

    cobc = find_cobc()
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    cpy_files = list(COPYBOOK_DIR.glob("*.cpy"))

    cee_src = HARNESS_DIR / "CEE3ABD.cbl"
    cee_bin = BIN_DIR / f"CEE3ABD{module_ext()}"
    mod_src = COBOL_DIR / f"{mod}.cbl"
    mod_bin = BIN_DIR / f"{mod}{module_ext()}"
    drv_src = HARNESS_DIR / f"{mod}_BATCH.cbl"
    drv_bin = BIN_DIR / f"{mod}_BATCH{exe_ext()}"

    compile_jobs = [
        ("CEE3ABD", [cobc, "-m", "-std=ibm", "-I", str(COPYBOOK_DIR), "-o", str(cee_bin), str(cee_src)], cee_bin, [cee_src]),
        (mod, [cobc, "-m", "-std=ibm", "-I", str(COPYBOOK_DIR), "-o", str(mod_bin), str(mod_src)], mod_bin, [mod_src, *cpy_files]),
        (f"{mod}_BATCH", [cobc, "-x", "-std=ibm", "-I", str(COPYBOOK_DIR), "-o", str(drv_bin), str(drv_src)], drv_bin, [drv_src, *cpy_files]),
    ]

    for label, cmd, target, deps in compile_jobs:
        if force or _needs_rebuild(target, deps):
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(
                    f"GnuCOBOL compile failed for {label} (rc={proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
                )

    return {"cee_stub": cee_bin, "module": mod_bin, "harness": drv_bin}


def compile_all(force: bool = False) -> dict[str, dict[str, Path]]:
    """Compile all 3 CardDemo modules and return compiled artifact paths."""
    results: dict[str, dict[str, Path]] = {}
    for mod in SUPPORTED_MODULES:
        results[mod] = compile_module(mod, force=force)
    return results


if __name__ == "__main__":
    compiled = compile_all(force=True)
    for name, paths in compiled.items():
        print(f"[OK] {name}: module={paths['module'].name}, harness={paths['harness'].name}")
