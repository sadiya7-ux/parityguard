"""Gemini API client and offline FakeGeminiClient for ParityGuard."""

from __future__ import annotations

import json
import hashlib
import random
import re
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Protocol

from ai_layer.config import (
    CALL_LOG_PATH,
    MAX_OUTPUT_TOKENS,
    MAX_RETRIES,
    PRICE_TABLE,
    PROMPT_VERSION,
    RETRY_BACKOFF,
    TEMPERATURE,
    TOP_P,
    get_api_key,
    validate_model_id,
)
from ai_layer.schemas import GenResult


class TransientGeminiError(RuntimeError):
    """Raised on retryable HTTP 429 or 5xx Gemini API errors."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(f"HTTP {status_code}: {message}")


class DailyQuotaExceeded(TransientGeminiError):
    """Raised for a Gemini daily request quota 429; this error is never retried."""


class CallBudget(Protocol):
    def reserve_call(
        self,
        *,
        arm: str,
        module: str,
        run_idx: int,
        step: str,
        model: str = "",
    ) -> int: ...


def _is_daily_quota_exception(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    try:
        status_code = int(status)
    except (TypeError, ValueError):
        return False
    if status_code != 429:
        return False
    message = str(exc).lower()
    markers = (
        "per day",
        "per_day",
        "perday",
        "requests/day",
        "requests per day",
        "daily quota",
        "daily limit",
        "quota_day",
        "quota/day",
    )
    return any(marker in message for marker in markers)


def _is_retryable_exception(exc: Exception) -> bool:
    """Return True if an exception represents a 429 or transient 5xx error."""
    if isinstance(exc, TransientGeminiError):
        return exc.status_code == 429 or 500 <= exc.status_code < 600
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status, int) and (status == 429 or 500 <= status < 600):
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "rate limit", "resource exhausted", "500", "502", "503", "504"))


def estimate_cost_inr(model: str, prompt_tokens: int, output_tokens: int) -> float:
    """Estimate call cost in INR from PRICE_TABLE (marked as estimates)."""
    rates = PRICE_TABLE.get(model)
    if not rates:
        return 0.0
    in_cost = (prompt_tokens / 1_000_000.0) * rates["input_per_1m_inr"]
    out_cost = (output_tokens / 1_000_000.0) * rates["output_per_1m_inr"]
    return round(in_cost + out_cost, 6)


def _append_call_log(
    log_path: Path,
    record: dict[str, Any],
    on_call: Callable[[dict[str, Any]], None] | None = None,
    *,
    client: Literal["fake", "gemini"],
) -> None:
    """Append one tagged JSON line per client call and notify optional callback."""
    record = {**record, "client": client}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, separators=(",", ":")) + "\n")
    if on_call is not None:
        on_call(record)


def _write_call_audit(
    audit_dir: Path | None,
    *,
    prompt: str,
    response: str,
    prompt_version: str,
    module: str,
    arm: str,
    run_idx: int,
    step: str,
    attempt: int,
    model: str,
    client: Literal["fake", "gemini"],
    error: str | None,
) -> None:
    if audit_dir is None:
        return
    audit_dir.mkdir(parents=True, exist_ok=True)
    safe_step = re.sub(r"[^A-Za-z0-9_.-]", "_", step)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "client": client,
        "module": module,
        "arm": arm,
        "run_idx": run_idx,
        "step": step,
        "attempt": attempt,
        "model": model,
        "prompt_version": prompt_version,
        "prompt_text": prompt,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "response_text": response,
        "response_sha256": hashlib.sha256(response.encode("utf-8")).hexdigest(),
        "error": error,
    }
    audit_path = audit_dir / f"{safe_step}_attempt_{attempt}_{uuid.uuid4().hex}.json"
    audit_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class GeminiClient:
    """Production Gemini client with retry, backoff+jitter, cost tracking, and JSONL logging."""

    client_type: Literal["fake", "gemini"] = "gemini"

    def __init__(
        self,
        *,
        log_path: Path | None = None,
        on_call: Callable[[dict[str, Any]], None] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        max_retries: int = MAX_RETRIES,
        retry_backoff: float = RETRY_BACKOFF,
    ) -> None:
        self.log_path = log_path or CALL_LOG_PATH
        self.on_call = on_call
        self.sleep_fn = sleep_fn
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self._sdk_client: Any = None
        self._validated_model_catalog = False
        self.api_attempts = 0

    def _get_sdk_client(self) -> Any:
        if self._sdk_client is None:
            from google import genai  # Lazy import so offline tests work cleanly

            api_key = get_api_key()
            self._sdk_client = genai.Client(api_key=api_key)
        return self._sdk_client

    def _call_api(self, prompt: str, model: str) -> tuple[str, int, int, Any]:
        from google.genai import types

        client = self._get_sdk_client()
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=TEMPERATURE,
                top_p=TOP_P,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            ),
        )
        text = response.text or ""
        usage = getattr(response, "usage_metadata", None)
        prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        return text, prompt_tokens, output_tokens, response

    def _validate_model_catalog(self) -> None:
        if self._validated_model_catalog:
            return
        from ai_layer.model_registry import validate_pinned_models_available

        validate_pinned_models_available(self._get_sdk_client().models.list())
        self._validated_model_catalog = True

    def generate(
        self,
        prompt: str,
        model: str,
        *,
        arm: str,
        module: str,
        run_idx: int,
        step: str,
        budget_tracker: CallBudget | None = None,
        audit_dir: Path | None = None,
        pre_call_guard: Callable[[str], None] | None = None,
    ) -> GenResult:
        """Call Gemini with exponential backoff + jitter on 429/5xx, logging every attempt."""
        validated_model = validate_model_id(model)
        if audit_dir is None or pre_call_guard is None:
            raise RuntimeError(
                "Gemini generation requires a run-scoped audit directory and held-out pre-call guard."
            )
        pre_call_guard(prompt)
        self._validate_model_catalog()
        t0 = time.monotonic()
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            pre_call_guard(prompt)
            if budget_tracker is not None:
                budget_tracker.reserve_call(
                    arm=arm,
                    module=module,
                    run_idx=run_idx,
                    step=step,
                    model=validated_model,
                )
            self.api_attempts += 1
            try:
                text, p_tok, o_tok, raw = self._call_api(prompt, validated_model)
            except Exception as exc:
                last_exc = exc
                latency_s = round(time.monotonic() - t0, 4)
                _write_call_audit(
                    audit_dir,
                    prompt=prompt,
                    response="",
                    prompt_version=PROMPT_VERSION,
                    module=module,
                    arm=arm,
                    run_idx=run_idx,
                    step=step,
                    attempt=attempt + 1,
                    model=validated_model,
                    client=self.client_type,
                    error=str(exc),
                )
                if _is_daily_quota_exception(exc):
                    _append_call_log(
                        self.log_path,
                        {
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "arm": arm,
                            "module": module,
                            "run_idx": run_idx,
                            "step": step,
                            "model": validated_model,
                            "prompt_version": PROMPT_VERSION,
                            "prompt_tokens": 0,
                            "output_tokens": 0,
                            "latency_s": latency_s,
                            "cost_inr": 0.0,
                            "attempt": attempt + 1,
                            "error": str(exc),
                            "quota_exhausted": "daily",
                        },
                        on_call=self.on_call,
                        client=self.client_type,
                    )
                    raise DailyQuotaExceeded(429, str(exc)) from exc
                if _is_retryable_exception(exc) and attempt < self.max_retries:
                    _append_call_log(
                        self.log_path,
                        {
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "arm": arm,
                            "module": module,
                            "run_idx": run_idx,
                            "step": step,
                            "model": validated_model,
                            "prompt_version": PROMPT_VERSION,
                            "prompt_tokens": 0,
                            "output_tokens": 0,
                            "latency_s": latency_s,
                            "cost_inr": 0.0,
                            "attempt": attempt + 1,
                            "error": str(exc),
                        },
                        on_call=self.on_call,
                        client=self.client_type,
                    )
                    delay = self.retry_backoff * (2**attempt) + random.uniform(0.0, 0.5)
                    self.sleep_fn(delay)
                    continue
                _append_call_log(
                    self.log_path,
                    {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "arm": arm,
                        "module": module,
                        "run_idx": run_idx,
                        "step": step,
                        "model": validated_model,
                        "prompt_version": PROMPT_VERSION,
                        "prompt_tokens": 0,
                        "output_tokens": 0,
                        "latency_s": latency_s,
                        "cost_inr": 0.0,
                        "attempt": attempt + 1,
                        "error": str(exc),
                    },
                    on_call=self.on_call,
                    client=self.client_type,
                )
                raise

            latency_s = round(time.monotonic() - t0, 4)
            cost_inr = estimate_cost_inr(validated_model, p_tok, o_tok)
            result = GenResult(
                text=text,
                model=validated_model,
                prompt_tokens=p_tok,
                output_tokens=o_tok,
                latency_s=latency_s,
                cost_inr=cost_inr,
                raw_response=raw,
                error=None,
                prompt_version=PROMPT_VERSION,
            )
            _write_call_audit(
                audit_dir,
                prompt=prompt,
                response=text,
                prompt_version=PROMPT_VERSION,
                module=module,
                arm=arm,
                run_idx=run_idx,
                step=step,
                attempt=attempt + 1,
                model=validated_model,
                client=self.client_type,
                error=None,
            )
            _append_call_log(
                self.log_path,
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "arm": arm,
                    "module": module,
                    "run_idx": run_idx,
                    "step": step,
                    "model": validated_model,
                    "prompt_version": PROMPT_VERSION,
                    "prompt_tokens": p_tok,
                    "output_tokens": o_tok,
                    "latency_s": latency_s,
                    "cost_inr": cost_inr,
                    "attempt": attempt + 1,
                    "error": None,
                },
                on_call=self.on_call,
                client=self.client_type,
            )
            return result

        assert last_exc is not None
        raise last_exc


class FakeGeminiClient:
    """Offline test double for GeminiClient with scripted responses, retries, and failures."""

    client_type: Literal["fake", "gemini"] = "fake"

    def __init__(
        self,
        *,
        responses: list[str | Exception] | None = None,
        handler: Callable[[str, str, str, str, int, str], str | Exception] | None = None,
        log_path: Path | None = None,
        on_call: Callable[[dict[str, Any]], None] | None = None,
        sleep_fn: Callable[[float], None] = lambda _: None,
        max_retries: int = MAX_RETRIES,
        retry_backoff: float = RETRY_BACKOFF,
    ) -> None:
        self._responses = list(responses) if responses is not None else []
        self._handler = handler
        self._temporary_log_dir = None
        if log_path is None:
            self._temporary_log_dir = tempfile.TemporaryDirectory(prefix="parityguard-fake-log-")
            self.log_path = Path(self._temporary_log_dir.name) / "call_log.jsonl"
        else:
            self.log_path = log_path
        self.on_call = on_call
        self.sleep_fn = sleep_fn
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self.calls: list[dict[str, Any]] = []
        self.sleep_delays: list[float] = []

    def __del__(self) -> None:
        temporary_log_dir = getattr(self, "_temporary_log_dir", None)
        if temporary_log_dir is not None:
            temporary_log_dir.cleanup()

    @classmethod
    def retry_then_success_scenario(cls, final_text: str, **kwargs: Any) -> "FakeGeminiClient":
        """Build a client that fails with HTTP 429 twice, then succeeds."""
        return cls(
            responses=[
                TransientGeminiError(429, "Rate limit exceeded"),
                TransientGeminiError(429, "Rate limit exceeded"),
                final_text,
            ],
            **kwargs,
        )

    @classmethod
    def permanent_failure_scenario(cls, status_code: int = 503, **kwargs: Any) -> "FakeGeminiClient":
        """Build a client that always fails with a transient error until MAX_RETRIES is exhausted."""
        failures: list[str | Exception] = [
            TransientGeminiError(status_code, "Service unavailable") for _ in range(MAX_RETRIES + 2)
        ]
        return cls(responses=failures, **kwargs)

    @classmethod
    def broken_then_repaired_scenario(
        cls,
        rules_json: str,
        broken_code: str,
        repaired_code: str,
        **kwargs: Any,
    ) -> "FakeGeminiClient":
        """Build a client returning rules, a deliberately broken translation, then repaired code."""
        return cls(responses=[rules_json, broken_code, repaired_code], **kwargs)

    def _next_outcome(
        self,
        prompt: str,
        model: str,
        arm: str,
        module: str,
        run_idx: int,
        step: str,
    ) -> str:
        if self._handler is not None:
            outcome = self._handler(prompt, model, arm, module, run_idx, step)
        elif self._responses:
            outcome = self._responses.pop(0)
        else:
            outcome = f"# FakeGeminiClient default response for {module} ({arm}/{step})\n"

        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def generate(
        self,
        prompt: str,
        model: str,
        *,
        arm: str,
        module: str,
        run_idx: int,
        step: str,
        audit_dir: Path | None = None,
        pre_call_guard: Callable[[str], None] | None = None,
    ) -> GenResult:
        """Simulate Gemini generation with retry/backoff, logging, and token accounting."""
        t0 = time.monotonic()
        for attempt in range(self.max_retries + 1):
            if pre_call_guard is not None:
                pre_call_guard(prompt)
            self.calls.append(
                {
                    "arm": arm,
                    "module": module,
                    "run_idx": run_idx,
                    "step": step,
                    "model": model,
                    "attempt": attempt + 1,
                    "prompt": prompt,
                }
            )
            try:
                text = self._next_outcome(prompt, model, arm, module, run_idx, step)
                p_tok = max(1, len(prompt) // 4)
                o_tok = max(1, len(text) // 4)
                latency_s = round(time.monotonic() - t0, 4)
                cost_inr = estimate_cost_inr(model, p_tok, o_tok)
                result = GenResult(
                    text=text,
                    model=model,
                    prompt_tokens=p_tok,
                    output_tokens=o_tok,
                    latency_s=latency_s,
                    cost_inr=cost_inr,
                    raw_response={"fake": True, "attempt": attempt + 1},
                    error=None,
                    prompt_version=PROMPT_VERSION,
                )
                _write_call_audit(
                    audit_dir,
                    prompt=prompt,
                    response=text,
                    prompt_version=PROMPT_VERSION,
                    module=module,
                    arm=arm,
                    run_idx=run_idx,
                    step=step,
                    attempt=attempt + 1,
                    model=model,
                    client=self.client_type,
                    error=None,
                )
                _append_call_log(
                    self.log_path,
                    {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "arm": arm,
                        "module": module,
                        "run_idx": run_idx,
                        "step": step,
                        "model": model,
                        "prompt_version": PROMPT_VERSION,
                        "prompt_tokens": p_tok,
                        "output_tokens": o_tok,
                        "latency_s": latency_s,
                        "cost_inr": cost_inr,
                        "attempt": attempt + 1,
                        "error": None,
                        "fake": True,
                    },
                    on_call=self.on_call,
                    client=self.client_type,
                )
                return result
            except Exception as exc:
                _write_call_audit(
                    audit_dir,
                    prompt=prompt,
                    response="",
                    prompt_version=PROMPT_VERSION,
                    module=module,
                    arm=arm,
                    run_idx=run_idx,
                    step=step,
                    attempt=attempt + 1,
                    model=model,
                    client=self.client_type,
                    error=str(exc),
                )
                if _is_retryable_exception(exc) and attempt < self.max_retries:
                    _append_call_log(
                        self.log_path,
                        {
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "arm": arm,
                            "module": module,
                            "run_idx": run_idx,
                            "step": step,
                            "model": model,
                            "prompt_version": PROMPT_VERSION,
                            "prompt_tokens": 0,
                            "output_tokens": 0,
                            "latency_s": round(time.monotonic() - t0, 4),
                            "cost_inr": 0.0,
                            "attempt": attempt + 1,
                            "error": str(exc),
                            "fake": True,
                        },
                        on_call=self.on_call,
                        client=self.client_type,
                    )
                    delay = self.retry_backoff * (2**attempt)
                    self.sleep_delays.append(delay)
                    self.sleep_fn(delay)
                    continue
                latency_s = round(time.monotonic() - t0, 4)
                _append_call_log(
                    self.log_path,
                    {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "arm": arm,
                        "module": module,
                        "run_idx": run_idx,
                        "step": step,
                        "model": model,
                        "prompt_version": PROMPT_VERSION,
                        "prompt_tokens": 0,
                        "output_tokens": 0,
                        "latency_s": latency_s,
                        "cost_inr": 0.0,
                        "attempt": attempt + 1,
                        "error": str(exc),
                        "fake": True,
                    },
                    on_call=self.on_call,
                    client=self.client_type,
                )
                raise

        raise RuntimeError("Unreachable retry loop exit")
