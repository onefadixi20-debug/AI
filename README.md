# PentestAI — bilingual pentest assistant (RU/EN)

An AI assistant specialized in **authorized** penetration testing, CTF
challenges, and defensive-security education. Built on top of any
OpenAI-compatible LLM (DeepSeek, Groq, OpenAI, local Ollama) with a
retrieval-augmented knowledge base (HackTricks, OWASP, CVE descriptions,
CTF writeups) and a small set of safe, sandboxed recon tools.

> **Ethical use only.** Active tools refuse to run against targets that
> are not in your `AUTHORIZED_TARGETS` list. This project is for
> learning, CTFs (HTB, THM, picoCTF), bug-bounty on in-scope targets,
> and your own infrastructure.

---

## Roadmap

- **Phase 1 — MVP agent (this repo, now)**
  API-based LLM + RAG + tool calling + bilingual CLI.
- **Phase 2 — Fine-tuning (once 5090 is rented)**
  LoRA fine-tune of Qwen2.5-Coder-7B on:
  - math reasoning (GSM8K, MATH, DeepMind-math)
  - code (HumanEval, MBPP, APPS)
  - pentest (CTF writeups, HTB walkthroughs, CVE PoCs, HackTricks pages)
- **Phase 3 — Full agentic loop**
  Planner / executor / memory, plus a proper web UI.

---

## Quick start

```bash
# 1. Clone & install
git clone https://github.com/onefadixi20-debug/AI.git pentest-ai
cd pentest-ai
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# edit .env and put at least one API key (DeepSeek recommended)

# 3. (optional) build the knowledge base
python scripts/ingest.py --source hacktricks --source owasp

# 4. Chat
python cli.py               # Russian by default
python cli.py --lang en     # English
```

## Project layout

```
AI/
├── cli.py                  # interactive CLI
├── src/
│   ├── llm.py              # provider abstraction (DeepSeek/Groq/OpenAI/Ollama)
│   ├── prompts.py          # bilingual system prompts
│   ├── rag.py              # ChromaDB retrieval
│   ├── tools.py            # safe recon tools + guardrails
│   └── agent.py            # main agent loop (tool-calling)
├── scripts/
│   └── ingest.py           # populate the RAG knowledge base
├── data/                   # vector DB lives here (gitignored)
└── .env.example
```

## Legal

Running active scans (`nmap`, HTTP probing, etc.) against systems you
do not own or do not have written permission to test is illegal in most
jurisdictions. The authors take no responsibility for misuse.
