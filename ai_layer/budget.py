"""Call-budget estimation and persistent atomic call counter for ParityGuard."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ai_layer.config import CALL_BUDGET, MAX_REPAIRS, RESULTS_DIR
from ai_layer.schemas import ArmName, ModuleBundle


class BudgetExceeded(RuntimeError):
    """Raised BEFORE any Gemini call when CALL_BUDGET would be exceeded."""


def estimate_calls(
    modules: list[ModuleBundle] | int,
    arms: list[ArmName],
    runs: int,
) -> int:
    """Estimate maximum Gemini calls: extract + translate + MAX_REPAIRS for C, 1 for A/B."""
    if isinstance(modules, int):
        supported_count = modules
    else:
        supported_count = sum(1 for m in modules if m.status == "supported")

    per_run = 0
    for arm in arms:
        if arm in ("A", "B"):
            per_run += 1
        elif arm == "C":
            per_run += 1 + 1 + MAX_REPAIRS  # extract + translate + max repairs
    return supported_count * runs * per_run


class BudgetTracker:
    """Persistent JSON call counter that blocks calls before exceeding CALL_BUDGET."""

    def __init__(
        self,
        budget_path: Path | None = None,
        *,
        call_budget: int = CALL_BUDGET,
        dry_run: bool = False,
    ) -> None:
        self.budget_path = budget_path or (RESULTS_DIR / "budget.json")
        self.call_budget = call_budget
        self.dry_run = dry_run
        self._ensure_initialized()

    def _ensure_initialized(self) -> None:
        if not self.budget_path.exists():
            self._write_state(
                {
                    "DRY_RUN": self.dry_run,
                    "call_budget": self.call_budget,
                    "used_calls": 0,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "history": [],
                }
            )

    def _read_state(self) -> dict[str, Any]:
        if not self.budget_path.exists():
            self._ensure_initialized()
        return json.loads(self.budget_path.read_text(encoding="utf-8"))

    def _write_state(self, state: dict[str, Any]) -> None:
        self.budget_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.budget_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        tmp_path.replace(self.budget_path)

    @property
    def used_calls(self) -> int:
        return int(self._read_state().get("used_calls", 0))

    @property
    def remaining_calls(self) -> int:
        return max(0, self.call_budget - self.used_calls)

    def reserve_call(self, *, arm: str, module: str, run_idx: int, step: str) -> int:
        """Atomically check and increment used_calls BEFORE a Gemini call is made."""
        state = self._read_state()
        used = int(state.get("used_calls", 0))
        budget = int(state.get("call_budget", self.call_budget))
        if used + 1 > budget:
            raise BudgetExceeded(
                f"BudgetExceeded: used_calls={used} + 1 > call_budget={budget} "
                f"(blocked before {module}/{arm}/run_{run_idx}/{step})"
            )
        used += 1
        state["used_calls"] = used
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        history = list(state.get("history", []))
        history.append(
            {
                "call_num": used,
                "arm": arm,
                "module": module,
                "run_idx": run_idx,
                "step": step,
                "timestamp": state["updated_at"],
            }
        )
        state["history"] = history
        self._write_state(state)
        return used
