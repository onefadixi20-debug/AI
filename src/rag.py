"""
Minimal RAG over ChromaDB with local sentence-transformers embeddings.
No API cost, runs fine on CPU for a few hundred thousand chunks.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

try:
    import chromadb
    from chromadb.utils import embedding_functions
except ImportError:  # pragma: no cover
    chromadb = None
    embedding_functions = None


@dataclass
class Doc:
    text: str
    metadata: dict
    id: str


class KnowledgeBase:
    """Small wrapper around a Chroma collection."""

    def __init__(
        self,
        db_path: str | None = None,
        collection: str | None = None,
        embedding_model: str | None = None,
    ):
        if chromadb is None:
            raise RuntimeError(
                "chromadb not installed. Run: pip install -r requirements.txt"
            )
        self.db_path = db_path or os.getenv("RAG_DB_PATH", "./data/chroma")
        self.collection_name = collection or os.getenv(
            "RAG_COLLECTION", "pentest_kb"
        )
        self.embedding_model = embedding_model or os.getenv(
            "EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
        )

        Path(self.db_path).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=self.db_path)

        ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=self.embedding_model
        )
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=ef,
            metadata={"hnsw:space": "cosine"},
        )

    # ---------- ingestion ----------
    def add(self, docs: Iterable[Doc], batch_size: int = 256) -> int:
        batch_ids: list[str] = []
        batch_texts: list[str] = []
        batch_meta: list[dict] = []
        total = 0
        for d in docs:
            batch_ids.append(d.id)
            batch_texts.append(d.text)
            batch_meta.append(d.metadata)
            if len(batch_ids) >= batch_size:
                self.collection.upsert(
                    ids=batch_ids, documents=batch_texts, metadatas=batch_meta
                )
                total += len(batch_ids)
                batch_ids, batch_texts, batch_meta = [], [], []
        if batch_ids:
            self.collection.upsert(
                ids=batch_ids, documents=batch_texts, metadatas=batch_meta
            )
            total += len(batch_ids)
        return total

    # ---------- retrieval ----------
    def search(self, query: str, k: int = 5) -> list[dict]:
        res = self.collection.query(query_texts=[query], n_results=k)
        hits: list[dict] = []
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        for text, meta, dist in zip(docs, metas, dists):
            hits.append({"text": text, "metadata": meta or {}, "distance": dist})
        return hits

    def count(self) -> int:
        return self.collection.count()


def format_context(hits: list[dict], max_chars: int = 4000) -> str:
    """Render retrieved chunks into a compact context block for the LLM."""
    if not hits:
        return ""
    parts: list[str] = []
    used = 0
    for i, h in enumerate(hits, 1):
        src = h["metadata"].get("source", "unknown")
        title = h["metadata"].get("title", "")
        header = f"[{i}] {title} — {src}"
        body = h["text"].strip()
        chunk = f"{header}\n{body}\n"
        if used + len(chunk) > max_chars:
            break
        parts.append(chunk)
        used += len(chunk)
    return "## Retrieved knowledge\n\n" + "\n---\n".join(parts)
