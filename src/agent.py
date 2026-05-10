"""
Main agent loop.

Flow:
1. Build system prompt (RU/EN) + optional RAG context.
2. Call LLM with tool schemas.
3. If LLM returns tool_calls, execute them, append results, loop.
4. Otherwise, return the assistant message.

Keeps rolling conversation history so you can chat continuously.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from .llm import LLM
from .prompts import system_prompt
from .tools import TOOL_SCHEMAS, call_tool

try:
    from .rag import KnowledgeBase, format_context
except Exception:  # chromadb may be unavailable
    KnowledgeBase = None
    format_context = None


@dataclass
class AgentConfig:
    language: str = "ru"
    rag_enabled: bool = True
    max_tool_rounds: int = 6


@dataclass
class Agent:
    llm: LLM = field(default_factory=LLM)
    config: AgentConfig = field(default_factory=AgentConfig)
    history: list[dict[str, Any]] = field(default_factory=list)
    kb: Any = None  # KnowledgeBase or None

    def __post_init__(self) -> None:
        self.history = [{"role": "system", "content": system_prompt(self.config.language)}]
        if (
            self.config.rag_enabled
            and os.getenv("RAG_ENABLED", "true").lower() in ("1", "true", "yes")
            and KnowledgeBase is not None
        ):
            try:
                self.kb = KnowledgeBase()
            except Exception:
                # RAG optional; keep running if it fails to init
                self.kb = None

    # ------------------------------------------------------------------
    def set_language(self, lang: str) -> None:
        self.config.language = lang
        self.history[0] = {"role": "system", "content": system_prompt(lang)}

    def reset(self) -> None:
        self.history = [
            {"role": "system", "content": system_prompt(self.config.language)}
        ]

    # ------------------------------------------------------------------
    def _inject_rag(self, user_message: str) -> None:
        if not self.kb:
            return
        try:
            hits = self.kb.search(user_message, k=5)
            if not hits:
                return
            ctx = format_context(hits) if format_context else ""
            if ctx:
                self.history.append({"role": "system", "content": ctx})
        except Exception:
            pass  # silently skip on failure

    # ------------------------------------------------------------------
    def ask(self, user_message: str) -> str:
        self._inject_rag(user_message)
        self.history.append({"role": "user", "content": user_message})

        for _ in range(self.config.max_tool_rounds):
            resp = self.llm.chat(self.history, tools=TOOL_SCHEMAS)
            msg = resp.choices[0].message

            # persist assistant turn
            entry: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
            if getattr(msg, "tool_calls", None):
                entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ]
            self.history.append(entry)

            if not getattr(msg, "tool_calls", None):
                return msg.content or ""

            # execute tool calls
            for tc in msg.tool_calls:
                result = call_tool(tc.function.name, tc.function.arguments)
                self.history.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.function.name,
                        "content": result,
                    }
                )

        return "[agent] tool-call round limit reached, stopping."
