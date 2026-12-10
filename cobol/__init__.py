"""ParityGuard COBOL oracle, compiler, typed diff, and verification package."""

from cobol.compiler import compile_all, compile_module
from cobol.diff import diff_outputs, split_diff_summary
from cobol.runner import run_cobol
from cobol.schemas import MODULE_SPECS, SUPPORTED_MODULES

__all__ = [
    "MODULE_SPECS",
    "SUPPORTED_MODULES",
    "compile_all",
    "compile_module",
    "diff_outputs",
    "run_cobol",
    "split_diff_summary",
]
