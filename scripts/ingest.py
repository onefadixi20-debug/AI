"""
Populate the RAG knowledge base.

Sources:
  --source hacktricks : clone HackTricks markdown and index it
  --source owasp      : download OWASP Cheat Sheet Series and index it
  --source dir        : index a local directory of .md/.txt files
  --source cve        : small sample of CVE JSON from NVD feed

Usage:
    python scripts/ingest.py --source hacktricks --source owasp
    python scripts/ingest.py --source dir --path ./my_notes
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from tqdm import tqdm

# allow running as `python scripts/ingest.py`
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.rag import Doc, KnowledgeBase  # noqa: E402

load_dotenv()


# ---------- chunking ----------
def chunk_text(text: str, size: int = 900, overlap: int = 120) -> list[str]:
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    chunks = []
    i = 0
    while i < len(text):
        chunks.append(text[i : i + size])
        i += size - overlap
    return chunks


def _id(source: str, path: str, idx: int) -> str:
    h = hashlib.sha1(f"{source}:{path}:{idx}".encode()).hexdigest()[:16]
    return f"{source}-{h}"


# ---------- sources ----------
def iter_dir(root: Path, source_tag: str):
    exts = {".md", ".txt", ".rst"}
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in exts:
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if not text.strip():
                continue
            rel = str(p.relative_to(root))
            for i, chunk in enumerate(chunk_text(text)):
                yield Doc(
                    text=chunk,
                    metadata={
                        "source": source_tag,
                        "path": rel,
                        "title": p.stem,
                    },
                    id=_id(source_tag, rel, i),
                )


def clone_repo(url: str, dest: Path) -> None:
    if dest.exists():
        return
    subprocess.run(
        ["git", "clone", "--depth", "1", url, str(dest)],
        check=True,
    )


def ingest_hacktricks(kb: KnowledgeBase) -> int:
    tmp = Path(tempfile.gettempdir()) / "hacktricks"
    print(f"[hacktricks] cloning into {tmp} ...")
    try:
        clone_repo("https://github.com/HackTricks-wiki/hacktricks.git", tmp)
    except subprocess.CalledProcessError as e:
        print(f"[hacktricks] clone failed: {e}")
        return 0
    print("[hacktricks] indexing ...")
    docs = list(tqdm(iter_dir(tmp, "hacktricks")))
    return kb.add(docs)


def ingest_owasp(kb: KnowledgeBase) -> int:
    tmp = Path(tempfile.gettempdir()) / "owasp-cheatsheets"
    print(f"[owasp] cloning into {tmp} ...")
    try:
        clone_repo(
            "https://github.com/OWASP/CheatSheetSeries.git", tmp
        )
    except subprocess.CalledProcessError as e:
        print(f"[owasp] clone failed: {e}")
        return 0
    print("[owasp] indexing ...")
    docs = list(tqdm(iter_dir(tmp / "cheatsheets", "owasp")))
    return kb.add(docs)


def ingest_dir(kb: KnowledgeBase, path: str) -> int:
    root = Path(path).expanduser().resolve()
    if not root.exists():
        print(f"[dir] path not found: {root}")
        return 0
    print(f"[dir] indexing {root} ...")
    docs = list(tqdm(iter_dir(root, f"dir:{root.name}")))
    return kb.add(docs)


def ingest_cve_sample(kb: KnowledgeBase) -> int:
    """Tiny CVE starter sample — a placeholder you can expand later
    with the full NVD feed (https://nvd.nist.gov/vuln/data-feeds).
    """
    import requests

    url = (
        "https://services.nvd.nist.gov/rest/json/cves/2.0"
        "?resultsPerPage=200&pubStartDate=2024-01-01T00:00:00.000"
        "&pubEndDate=2024-02-01T00:00:00.000"
    )
    print("[cve] fetching sample from NVD ...")
    try:
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        payload = r.json()
    except Exception as e:
        print(f"[cve] NVD fetch failed: {e}")
        return 0

    docs = []
    for item in payload.get("vulnerabilities", []):
        c = item.get("cve", {})
        cve_id = c.get("id", "CVE-UNKNOWN")
        descs = c.get("descriptions", [])
        text_parts = [d.get("value", "") for d in descs if d.get("lang") == "en"]
        text = f"{cve_id}\n\n" + "\n".join(text_parts)
        if not text.strip():
            continue
        for i, chunk in enumerate(chunk_text(text, size=1500, overlap=0)):
            docs.append(
                Doc(
                    text=chunk,
                    metadata={"source": "nvd", "title": cve_id, "path": cve_id},
                    id=_id("cve", cve_id, i),
                )
            )
    return kb.add(docs)


# ---------- entrypoint ----------
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--source",
        action="append",
        choices=["hacktricks", "owasp", "cve", "dir"],
        required=True,
    )
    ap.add_argument("--path", help="path for --source dir")
    ap.add_argument("--reset", action="store_true", help="wipe the vector DB first")
    args = ap.parse_args()

    if args.reset:
        db_path = os.getenv("RAG_DB_PATH", "./data/chroma")
        if Path(db_path).exists():
            shutil.rmtree(db_path)
            print(f"[reset] deleted {db_path}")

    kb = KnowledgeBase()
    total = 0
    for src in args.source:
        if src == "hacktricks":
            total += ingest_hacktricks(kb)
        elif src == "owasp":
            total += ingest_owasp(kb)
        elif src == "cve":
            total += ingest_cve_sample(kb)
        elif src == "dir":
            if not args.path:
                print("--source dir requires --path")
                sys.exit(2)
            total += ingest_dir(kb, args.path)

    print(f"\nDone. Indexed {total} chunks. KB now has {kb.count()} total.")


if __name__ == "__main__":
    main()
