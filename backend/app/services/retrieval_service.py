import os
os.environ["ANONYMOUS_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY_IMPL"] = ""

try:
    import chromadb.telemetry.product.posthog as _chroma_posthog
    _chroma_posthog.Posthog.capture = lambda self, event: None
except Exception:
    pass

import logging
import os
import re

try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
except ImportError:
    chromadb = None
    ChromaSettings = None
from typing import Optional
from app.core.config import Settings
from app.services.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)

_KB_STOP_WORDS = frozenset({
    "what", "is", "are", "the", "of", "for", "in", "on", "to", "a", "an",
    "and", "or", "with", "how", "can", "i", "my", "me", "have", "has", "do",
    "does", "about", "tell", "symptoms", "treatment", "causes", "manage",
})


class RetrievalService:
    def __init__(self, settings: Settings, embedding_service: EmbeddingService):
        self.settings = settings
        self.embedding_service = embedding_service
        if chromadb is not None and ChromaSettings is not None:
            self.client = chromadb.PersistentClient(
                path=settings.CHROMA_PERSIST_DIR,
                settings=ChromaSettings(anonymized_telemetry=False)
            )
            self.collection = self.client.get_or_create_collection(
                name=settings.COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"}
            )
        else:
            self.client = None
            self.collection = None

    def add_documents(self, ids: list[str], documents: list[str], metadatas: list[dict]):
        if self.collection is None:
            return
        embeddings = self.embedding_service.embed_batch(documents)
        self.collection.add(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas
        )

    @staticmethod
    def _find_kb_directories() -> list[str]:
        """Locate bundled medical_knowledge markdown directories."""
        here = os.path.dirname(os.path.abspath(__file__))
        backend_dir = os.path.abspath(os.path.join(here, "..", ".."))
        repo_dir = os.path.abspath(os.path.join(backend_dir, ".."))
        candidates = [
            os.path.join(backend_dir, "medical_knowledge"),
            os.path.join(os.getcwd(), "medical_knowledge"),
            os.path.join(repo_dir, "data", "medical_knowledge"),
            os.path.join(os.getcwd(), "data", "medical_knowledge"),
        ]
        seen: list[str] = []
        for path in candidates:
            norm = os.path.normpath(path)
            if norm not in seen and os.path.isdir(norm):
                seen.append(norm)
        return seen

    def _keyword_fallback_query(
        self, query_text: str, top_k: int = 5, min_score: float = 0.45
    ) -> list[dict]:
        """Lightweight lexical search over local medical_knowledge markdown files.

        Used when ChromaDB is empty, embeddings are rate-limited, or vector
        dimensions mismatch after an embedding-model change.
        """
        tokens = [
            tok
            for tok in re.findall(r"[a-z0-9]+", (query_text or "").lower())
            if len(tok) > 2 and tok not in _KB_STOP_WORDS
        ]
        if not tokens:
            return []

        kb_dirs = self._find_kb_directories()
        if not kb_dirs:
            return []

        scored: list[dict] = []
        seen_files: set[str] = set()
        for kb_dir in kb_dirs:
            for fname in sorted(os.listdir(kb_dir)):
                if not fname.endswith((".md", ".txt")) or fname in seen_files:
                    continue
                seen_files.add(fname)
                fpath = os.path.join(kb_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as fh:
                        raw = fh.read()
                except OSError:
                    continue

                sections = re.split(r"(?=^#{1,3}\s+)", raw, flags=re.MULTILINE)
                if len(sections) <= 1:
                    sections = [raw[i : i + 1200] for i in range(0, len(raw), 1000)]

                title_base = os.path.splitext(fname)[0].replace("_", " ").title()
                for sec in sections:
                    sec_clean = sec.strip()
                    if len(sec_clean) < 40:
                        continue
                    sec_lower = sec_clean.lower()
                    title_bonus = 0.15 if any(t in title_base.lower() for t in tokens) else 0.0
                    matched = sum(1 for t in set(tokens) if re.search(rf"\b{re.escape(t)}\b", sec_lower))
                    if matched == 0:
                        continue
                    coverage = matched / len(set(tokens))
                    score = round(min(0.90, 0.20 + 0.50 * coverage + title_bonus), 4)
                    if score >= min_score:
                        scored.append({
                            "title": title_base,
                            "content": sec_clean[:1200],
                            "relevance_score": score,
                            "source": fname,
                        })

        scored.sort(key=lambda item: item["relevance_score"], reverse=True)
        return scored[:top_k]

    def query(self, query_text: str, top_k: Optional[int] = None, min_score: float = 0.45) -> list[dict]:
        k = top_k or self.settings.TOP_K_RETRIEVAL
        sources: list[dict] = []
        try:
            if self.collection is not None and self.collection.count() > 0:
                query_embedding = self.embedding_service.embed(query_text)
                results = self.collection.query(
                    query_embeddings=[query_embedding],
                    n_results=k * 2
                )
                if results["documents"] and results["documents"][0]:
                    for i, doc in enumerate(results["documents"][0]):
                        dist = results["distances"][0][i] if results["distances"] else 0
                        rel_score = 1.0 - dist
                        if rel_score >= min_score:
                            source = results["metadatas"][0][i].get("source", "")
                            sources.append({
                                "title": results["metadatas"][0][i].get("title", "Unknown"),
                                "content": doc,
                                "relevance_score": rel_score,
                                "source": source
                            })
        except Exception as exc:  # noqa: BLE001 - RAG is best-effort
            # Embedding errors (429 / outage / missing key) or Chroma dimension
            # mismatches after switching embedding models must never fail the
            # whole chat request: degrade cleanly to local lexical KB search.
            logger.warning(
                "RAG vector query unavailable (%s); falling back to local KB search", exc
            )

        if not sources:
            sources = self._keyword_fallback_query(query_text, top_k=k, min_score=min_score)
        return sources[:k]

    def query_by_source(self, source: str, top_k: Optional[int] = None) -> list[dict]:
        if self.collection is None:
            return []
        results = self.collection.get(
            where={"source": source},
            limit=top_k or 20
        )
        chunks = []
        if results["documents"]:
            for i, doc in enumerate(results["documents"]):
                chunks.append({
                    "title": results["metadatas"][i].get("title", "Unknown"),
                    "content": doc,
                    "source": results["metadatas"][i].get("source", ""),
                })
        return chunks

    def get_context(self, query_text: str) -> str:
        sources = self.query(query_text)
        if not sources:
            return ""
        context_parts = []
        for src in sources:
            context_parts.append(f"Source: {src['title']}\n{src['content']}")
        return "\n\n".join(context_parts)
