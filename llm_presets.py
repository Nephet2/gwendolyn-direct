"""LLM backend presets and live model discovery for Gwendolyn Direct.

Supports LM Studio, Ollama, llama.cpp / llama-server, and custom OpenAI-compatible endpoints.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LLMPreset:
    label: str
    backend: str       # "openai" | "ollama"
    base_url: str
    default_model: str


LLM_PRESETS: tuple[LLMPreset, ...] = (
    LLMPreset("LM Studio (local :1234)", "openai", "http://127.0.0.1:1234/v1", ""),
    LLMPreset("Ollama (local :11434)", "ollama", "http://127.0.0.1:11434", "qwen3:14b"),
    LLMPreset("llama.cpp / llama-server (:8091)", "openai", "http://127.0.0.1:8091/v1", "gwendolyn"),
    LLMPreset("Custom", "openai", "", ""),
)

PRESET_BY_LABEL: dict[str, LLMPreset] = {p.label: p for p in LLM_PRESETS}


def active_base_url(cfg: dict[str, Any]) -> str:
    backend = str(cfg.get("llm_backend") or "ollama").strip().lower()
    if backend == "ollama":
        return str(cfg.get("ollama_base") or "http://127.0.0.1:11434").strip()
    return str(cfg.get("openai_base") or "http://127.0.0.1:8091/v1").strip()


def active_model_name(cfg: dict[str, Any]) -> str:
    backend = str(cfg.get("llm_backend") or "ollama").strip().lower()
    if backend == "ollama":
        return str(cfg.get("ollama_model") or "").strip()
    return str(cfg.get("openai_model") or "").strip()


def detect_preset_label(cfg: dict[str, Any]) -> str:
    backend = str(cfg.get("llm_backend") or "ollama").strip().lower()
    url = active_base_url(cfg).rstrip("/").lower()
    if backend == "ollama" and url in ("http://127.0.0.1:11434", "http://localhost:11434"):
        return "Ollama (local :11434)"
    if backend == "openai" and url in ("http://127.0.0.1:1234/v1", "http://localhost:1234/v1"):
        return "LM Studio (local :1234)"
    if backend == "openai" and url in ("http://127.0.0.1:8091/v1", "http://localhost:8091/v1"):
        return "llama.cpp / llama-server (:8091)"
    return "Custom"


def apply_llm_settings(
    cfg: dict[str, Any],
    *,
    preset_label: str,
    base_url: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Apply an LLM preset and optional explicit URL/model onto *cfg* in place."""
    preset = PRESET_BY_LABEL.get(preset_label)
    if preset is None:
        raise ValueError(f"Unknown LLM preset: {preset_label!r}")
    if preset.label == "Custom":
        url = (base_url or active_base_url(cfg)).strip()
        backend = "ollama" if url.rstrip("/").endswith(":11434") else str(cfg.get("llm_backend") or "openai").strip().lower()
        if backend not in ("openai", "ollama"):
            backend = "openai"
    else:
        backend = preset.backend
        url = (base_url or preset.base_url).strip() or preset.base_url
    cfg["llm_backend"] = backend
    if backend == "ollama":
        cfg["ollama_base"] = url
        if model is not None and model.strip():
            cfg["ollama_model"] = model.strip()
        elif preset.default_model and not str(cfg.get("ollama_model") or "").strip():
            cfg["ollama_model"] = preset.default_model
    else:
        cfg["openai_base"] = url
        if model is not None and model.strip():
            cfg["openai_model"] = model.strip()
        elif preset.default_model and not str(cfg.get("openai_model") or "").strip():
            cfg["openai_model"] = preset.default_model
    return cfg


def parse_models_payload(backend: str, payload: Any) -> list[str]:
    """Extract model IDs from an OpenAI `/v1/models` or Ollama `/api/tags` JSON body."""
    if not isinstance(payload, dict):
        return []
    if backend == "ollama":
        rows = payload.get("models") or []
        return [str(r["name"]).strip() for r in rows if isinstance(r, dict) and str(r.get("name") or "").strip()]
    rows = payload.get("data") or []
    return [str(r["id"]).strip() for r in rows if isinstance(r, dict) and str(r.get("id") or "").strip()]


def detect_loaded_models(cfg: dict[str, Any], session: Any, *, timeout: float = 2.5) -> list[str]:
    """Query the configured LLM server for loaded model IDs."""
    backend = str(cfg.get("llm_backend") or "ollama").strip().lower()
    url = active_base_url(cfg).rstrip("/")
    endpoint = f"{url}/api/tags" if backend == "ollama" else f"{url}/models"
    resp = session.get(endpoint, timeout=timeout)
    resp.raise_for_status()
    return parse_models_payload(backend, resp.json())
