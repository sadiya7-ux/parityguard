"""Helpers for validating Gemini model availability and generateContent support."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ai_layer.config import MODEL_EXTRACT, MODEL_MAIN


def _model_id(name: str) -> str:
    return name.removeprefix("models/")


def generate_content_model_ids(models: Iterable[Any]) -> set[str]:
    """Return model IDs whose SDK-supported actions include generateContent."""
    model_ids: set[str] = set()
    for model in models:
        name = getattr(model, "name", None)
        actions = getattr(model, "supported_actions", None)
        if actions is None:
            actions = getattr(model, "supported_generation_methods", None)
        if name and actions and "generateContent" in actions:
            model_ids.add(_model_id(str(name)))
    return model_ids


def validate_pinned_models_available(models: Iterable[Any]) -> set[str]:
    """Fail before generation if either pinned model is absent or not generative."""
    available = generate_content_model_ids(models)
    pinned = {MODEL_EXTRACT, MODEL_MAIN}
    missing = sorted(pinned - available)
    if missing:
        raise RuntimeError(
            "Pinned Gemini models missing from the generateContent model list: "
            + ", ".join(missing)
        )
    return available
