"""Semantic policy search kept separate from the current agent workflow."""
import math
from dataclasses import dataclass
from functools import lru_cache

from ..config import settings
from .embeddings import get_embedder
from .vector_store import ChromaVectorStore, VectorStoreError, get_vector_store


@dataclass(frozen=True)
class RetrievedPolicyChunk:
    text: str
    source: str
    section_title: str
    chunk_index: int
    similarity: float
    metadata: dict


@dataclass(frozen=True)
class RetrievalResult:
    status: str
    chunks: tuple[RetrievedPolicyChunk, ...]
    reason: str | None = None

    @property
    def has_context(self) -> bool:
        return self.status == "relevant"

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "reason": self.reason,
            "chunks": [
                {
                    "text": chunk.text,
                    "source": chunk.source,
                    "section_title": chunk.section_title,
                    "chunk_index": chunk.chunk_index,
                    "similarity": chunk.similarity,
                    "metadata": dict(chunk.metadata),
                }
                for chunk in self.chunks
            ],
        }


class PolicyRetriever:
    def __init__(self, embedder, vector_store: ChromaVectorStore, *, top_k: int, relevance_threshold: float):
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be positive")
        if not math.isfinite(relevance_threshold) or not 0 <= relevance_threshold <= 1:
            raise ValueError("relevance_threshold must be between 0 and 1")
        self.embedder = embedder
        self.vector_store = vector_store
        self.top_k = top_k
        self.relevance_threshold = relevance_threshold

    def retrieve(
        self,
        query: str,
        *,
        top_k: int | None = None,
        where: dict | None = None,
    ) -> RetrievalResult:
        if not isinstance(query, str) or not query.strip():
            return RetrievalResult("no_relevant_context", (), "empty_query")
        count = self.top_k if top_k is None else top_k
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError("top_k must be positive")

        stats = self.vector_store.stats()
        if not stats["exists"]:
            return RetrievalResult("no_relevant_context", (), "collection_missing")
        if stats["count"] == 0:
            return RetrievalResult("no_relevant_context", (), "empty_collection")

        query_vectors = self.embedder.embed([query])
        if len(query_vectors) != 1:
            raise ValueError("the embedder must return exactly one vector for a query")
        search = self.vector_store.search(query_vectors[0], top_k=count, where=where)
        if not search.collection_found:
            return RetrievalResult("no_relevant_context", (), "collection_missing")
        if search.collection_count == 0:
            return RetrievalResult("no_relevant_context", (), "empty_collection")

        matches = []
        for match in search.matches:
            similarity = 1.0 - match.distance
            if not math.isfinite(similarity):
                raise VectorStoreError("The vector store returned an invalid similarity score.")
            if similarity < self.relevance_threshold:
                continue
            metadata = dict(match.metadata)
            matches.append(RetrievedPolicyChunk(
                text=match.document,
                source=str(metadata.get("source", "")),
                section_title=str(metadata.get("section_title", "")),
                chunk_index=int(metadata.get("chunk_index", 0)),
                similarity=similarity,
                metadata=metadata,
            ))
        if not matches:
            return RetrievalResult("no_relevant_context", (), "below_relevance_threshold")
        return RetrievalResult("relevant", tuple(matches))


class MockPolicyRetriever:
    """Canned retriever for offline tests and future agent-contract tests."""

    def __init__(self, result: RetrievalResult | None = None):
        self.result = result or RetrievalResult("no_relevant_context", (), "mock_no_context")
        self.queries: list[str] = []

    def retrieve(self, query: str, **_options) -> RetrievalResult:
        self.queries.append(query)
        return self.result


@lru_cache(maxsize=1)
def get_policy_retriever() -> PolicyRetriever:
    embedder = get_embedder(
        settings.embedding_model,
        settings.embedding_cache_directory,
        local_files_only=True,
    )
    store = get_vector_store(
        settings.chroma_persist_directory,
        settings.chroma_collection_name,
        settings.embedding_model,
    )
    return PolicyRetriever(
        embedder,
        store,
        top_k=settings.rag_top_k,
        relevance_threshold=settings.rag_relevance_threshold,
    )
