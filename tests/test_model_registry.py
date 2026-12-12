from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from ai_layer.config import MODEL_EXTRACT, MODEL_MAIN
from ai_layer.gemini_client import GeminiClient
from ai_layer.model_registry import (
    generate_content_model_ids,
    validate_pinned_models_available,
)


def _listed_model(model_id: str, actions: list[str]) -> SimpleNamespace:
    return SimpleNamespace(name=f"models/{model_id}", supported_actions=actions)


def test_extracts_only_generate_content_models() -> None:
    models = [
        _listed_model(MODEL_EXTRACT, ["generateContent"]),
        _listed_model(MODEL_MAIN, ["generateContent", "countTokens"]),
        _listed_model("embedding-only", ["embedContent"]),
    ]
    assert generate_content_model_ids(models) == {MODEL_EXTRACT, MODEL_MAIN}


def test_missing_pinned_model_fails_before_generation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    missing_model = "missing-extraction-model"
    monkeypatch.setattr("ai_layer.model_registry.MODEL_EXTRACT", missing_model)
    model_list = [_listed_model(MODEL_MAIN, ["generateContent"])]
    with pytest.raises(RuntimeError, match=missing_model):
        validate_pinned_models_available(model_list)

    client = GeminiClient(log_path=tmp_path / "calls.jsonl")
    client._sdk_client = SimpleNamespace(
        models=SimpleNamespace(list=lambda: model_list)
    )
    with patch.object(client, "_call_api") as generation:
        with pytest.raises(RuntimeError, match=missing_model):
            client.generate(
                "prompt",
                MODEL_MAIN,
                arm="A",
                module="CBACT04C",
                run_idx=1,
                step="translate",
                audit_dir=tmp_path / "audit",
                pre_call_guard=lambda _: None,
            )
        generation.assert_not_called()
