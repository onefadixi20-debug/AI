"""
Interactive CLI for PentestAI.

Usage:
    python cli.py                    # Russian (default)
    python cli.py --lang en
    python cli.py --provider groq
    python cli.py --no-rag
"""
from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from src.agent import Agent, AgentConfig
from src.llm import LLM, load_config

load_dotenv()
console = Console()


HELP_RU = """
Команды:
  /lang ru|en    — переключить язык
  /reset         — очистить историю диалога
  /history       — показать длину истории
  /help          — эта справка
  /exit          — выход
"""

HELP_EN = """
Commands:
  /lang ru|en    — switch language
  /reset         — clear conversation history
  /history       — show history length
  /help          — this help
  /exit          — quit
"""


def banner(agent: Agent) -> None:
    cfg = agent.llm.config
    rag_n = agent.kb.count() if agent.kb else 0
    safe = os.getenv("SAFE_MODE", "true")
    title = "PentestAI"
    body = (
        f"Provider : [cyan]{cfg.provider}[/cyan]   "
        f"Model : [cyan]{cfg.model}[/cyan]\n"
        f"Language : [cyan]{agent.config.language}[/cyan]   "
        f"RAG docs : [cyan]{rag_n}[/cyan]   "
        f"SAFE_MODE : [cyan]{safe}[/cyan]\n"
        f"Type [bold]/help[/bold] for commands, [bold]/exit[/bold] to quit."
    )
    console.print(Panel.fit(body, title=title, border_style="green"))


def handle_command(line: str, agent: Agent) -> bool:
    """Return True if handled as a command, False otherwise."""
    parts = line.strip().split()
    if not parts:
        return True
    cmd = parts[0].lower()
    if cmd in ("/exit", "/quit"):
        console.print("bye 👋")
        sys.exit(0)
    if cmd == "/help":
        console.print(HELP_RU if agent.config.language.startswith("ru") else HELP_EN)
        return True
    if cmd == "/reset":
        agent.reset()
        console.print("[yellow]history cleared[/yellow]")
        return True
    if cmd == "/history":
        console.print(f"messages in history: {len(agent.history)}")
        return True
    if cmd == "/lang":
        if len(parts) < 2:
            console.print(f"current lang: {agent.config.language}")
            return True
        agent.set_language(parts[1])
        console.print(f"[green]language switched to {parts[1]}[/green]")
        return True
    return False


def main() -> None:
    ap = argparse.ArgumentParser(prog="pentestai")
    ap.add_argument(
        "--lang",
        default=os.getenv("DEFAULT_LANGUAGE", "ru"),
        choices=["ru", "en"],
    )
    ap.add_argument("--provider", default=None, help="deepseek | groq | openai | ollama")
    ap.add_argument("--no-rag", action="store_true")
    args = ap.parse_args()

    try:
        llm = LLM(load_config(args.provider))
    except Exception as e:
        console.print(f"[red]LLM init failed:[/red] {e}")
        console.print(
            "Tip: copy .env.example to .env and fill in at least one API key."
        )
        sys.exit(1)

    agent = Agent(
        llm=llm,
        config=AgentConfig(language=args.lang, rag_enabled=not args.no_rag),
    )
    banner(agent)

    while True:
        try:
            prompt_txt = "[bold green]you>[/bold green] "
            console.print(prompt_txt, end="")
            line = input()
        except (EOFError, KeyboardInterrupt):
            console.print("\nbye 👋")
            break

        if not line.strip():
            continue
        if line.startswith("/") and handle_command(line, agent):
            continue

        try:
            answer = agent.ask(line)
        except Exception as e:
            console.print(f"[red]error:[/red] {e}")
            continue

        console.print(Panel(Markdown(answer or "[no content]"), border_style="blue"))


if __name__ == "__main__":
    main()
