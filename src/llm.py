"""
LLM provider abstraction.

All providers below expose an OpenAI-compatible Chat Completions API,
so we use the `openai` SDK for all of them and just swap base_url/api_key.
The only exception is Anthropic (optional).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Iterator

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()


@dataclass
class LLMConfig:
    provider: str
    model: str
    api_key: str
    base_url: str | None = None
    temperature: float = 0.3
    max_tokens: int = 2048


# Factory table: provider name -> (env var for key, default model, base_url)
_PROVIDERS: dict[str, dict[str, str | None]] = {
    "deepseek": {
        "key_env": "DEEPSEEK_API_KEY",
        "model_env": "DEEPSEEK_MODEL",
        "default_model": "deepseek-chat",
        "base_url": "https://api.deepseek.com/v1",
    },
    "groq": {
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "llama-3.3-70b-versatile",
        "base_url": "https://api.groq.com/openai/v1",
    },
    "openai": {
        "key_env": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
        "default_model": "gpt-4o-mini",
        "base_url": None,  # default
    },
    "ollama": {
        "key_env": None,  # no key needed
        "model_env": "OLLAMA_MODEL",
        "default_model": "qwen2.5-coder:7b",
        "base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
    },
}


def load_config(provider: str | None = None) -> LLMConfig:
    provider = (provider or os.getenv("DEFAULT_PROVIDER", "deepseek")).lower()
    if provider not in _PROVIDERS:
        raise ValueError(
            f"Unknown provider '{provider}'. Available: {list(_PROVIDERS)}"
        )

    spec = _PROVIDERS[provider]
    key_env = spec["key_env"]
    api_key = os.getenv(key_env, "") if key_env else "ollama"  # ollama ignores it
    if key_env and not api_key:
        raise RuntimeError(
            f"Provider '{provider}' selected but {key_env} is empty. "
            f"Set it in .env or pick another provider."
        )

    model = os.getenv(spec["model_env"], spec["default_model"])
    return LLMConfig(
        provider=provider,
        model=model,
        api_key=api_key,
        base_url=spec["base_url"],
    )


class LLM:
    """Thin wrapper over the OpenAI SDK that targets the selected provider."""

    def __init__(self, config: LLMConfig | None = None):
        self.config = config or load_config()
        self.client = OpenAI(
            api_key=self.config.api_key,
            base_url=self.config.base_url,
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        stream: bool = False,
        **kwargs: Any,
    ):
        params: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": kwargs.pop("temperature", self.config.temperature),
            "max_tokens": kwargs.pop("max_tokens", self.config.max_tokens),
        }
        if tools:
            params["tools"] = tools
            params["tool_choice"] = kwargs.pop("tool_choice", "auto")
        params.update(kwargs)

        if stream:
            params["stream"] = True
            return self._stream(params)
        return self.client.chat.completions.create(**params)

    def _stream(self, params: dict[str, Any]) -> Iterator[str]:
        for chunk in self.client.chat.completions.create(**params):
            delta = chunk.choices[0].delta
            if delta and delta.content:
                yield delta.content
