"""Call-budget estimation and persistent atomic call counter for ParityGuard."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Any

from ai_layer.config import CALL_BUDGET, LIMITS, MAX_REPAIRS, RESULTS_DIR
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
        daily_rpd_limits: dict[str, int] | None = None,
        run_call_cap: int | None = None,
    ) -> None:
        if run_call_cap is not None and run_call_cap < 0:
            raise ValueError("run_call_cap must be non-negative.")
        self.budget_path = budget_path or (RESULTS_DIR / "budget.json")
        self.call_budget = call_budget
        self.run_call_cap = run_call_cap
        self.dry_run = dry_run
        self.daily_rpd_limits = (
            {}
            if dry_run
            else daily_rpd_limits
            or {
                model: int(limits["rpd"])
                for model, limits in LIMITS.items()
                if limits.get("rpd", 0) > 0
            }
        )
        self.model_limits = {model: dict(limits) for model, limits in LIMITS.items()}
        self._ensure_initialized()
        self._run_start_used_calls = self.used_calls

    def begin_run(self) -> None:
        """Reset the per-run call-cap baseline while preserving the global counter."""
        self._run_start_used_calls = self.used_calls

    def _ensure_initialized(self) -> None:
        if not self.budget_path.exists():
            self._write_state(
                {
                    "DRY_RUN": self.dry_run,
                    "call_budget": self.call_budget,
                    "used_calls": 0,
                    "daily_rpd_limits": self.daily_rpd_limits,
                    "model_limits": self.model_limits,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "history": [],
                }
            )
            return

        state = self._read_state()
        configured_cap = min(int(state.get("call_budget", self.call_budget)), self.call_budget)
        if (
            state.get("call_budget") != configured_cap
            or state.get("daily_rpd_limits") != self.daily_rpd_limits
            or state.get("model_limits") != self.model_limits
        ):
            state["call_budget"] = configured_cap
            state["daily_rpd_limits"] = self.daily_rpd_limits
            state["model_limits"] = self.model_limits
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._write_state(state)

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
        global_remaining = max(0, self.call_budget - self.used_calls)
        if self.run_call_cap is None:
            return global_remaining
        run_used = max(0, self.used_calls - self._run_start_used_calls)
        return min(global_remaining, max(0, self.run_call_cap - run_used))

    @staticmethod
    def _quota_date(timestamp: str | None = None) -> str:
        now = datetime.fromisoformat(timestamp) if timestamp else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        return now.astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()

    def remaining_daily_calls(self, model: str) -> int | None:
        """Return this model's remaining local RPD allowance, or None if uncapped."""
        limit = self.daily_rpd_limits.get(model)
        if limit is None:
            return None
        state = self._read_state()
        today = self._quota_date()
        used_today = 0
        for item in state.get("history", []):
            entry_date = item.get("quota_date") or self._quota_date(item.get("timestamp"))
            if entry_date == today and (item.get("model") in (None, model)):
                used_today += 1
        return max(0, limit - used_today)

    def reserve_call(
        self,
        *,
        arm: str,
        module: str,
        run_idx: int,
        step: str,
        model: str = "",
    ) -> int:
        """Atomically check and increment used_calls BEFORE a Gemini call is made."""
        state = self._read_state()
        used = int(state.get("used_calls", 0))
        budget = min(int(state.get("call_budget", self.call_budget)), self.call_budget)
        run_used = max(0, used - self._run_start_used_calls)
        if self.run_call_cap is not None and run_used >= self.run_call_cap:
            raise BudgetExceeded(
                f"Run call cap exceeded: used_calls={run_used} >= run_call_cap={self.run_call_cap} "
                f"(blocked before {module}/{arm}/run_{run_idx}/{step})"
            )
        if model and self.remaining_daily_calls(model) == 0:
            raise BudgetExceeded(
                f"Daily RPD exhausted for model={model!r} on {self._quota_date()}; "
                f"blocked before {module}/{arm}/run_{run_idx}/{step}"
            )
        if used + 1 > budget:
            raise BudgetExceeded(
                f"BudgetExceeded: used_calls={used} + 1 > call_budget={budget} "
                f"(blocked before {module}/{arm}/run_{run_idx}/{step})"
            )
        used += 1
        state["call_budget"] = budget
        state["used_calls"] = used
        now = datetime.now(timezone.utc)
        state["updated_at"] = now.isoformat()
        history = list(state.get("history", []))
        history.append(
            {
                "call_num": used,
                "client": "gemini",
                "arm": arm,
                "module": module,
                "run_idx": run_idx,
                "step": step,
                "model": model,
                "quota_date": self._quota_date(now.isoformat()),
                "timestamp": state["updated_at"],
            }
        )
        state["history"] = history
        self._write_state(state)
        return used
