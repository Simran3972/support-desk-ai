"""Persistent ChromaDB adapter for policy-only vectors and metadata."""
import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("rag.vector_store")


class VectorStoreError(Exception):
    """A persistent vector-store operation failed."""


class CollectionNotFoundError(VectorStoreError):
    """The configured collection has not been ingested yet."""


class EmbeddingDimensionMismatch(VectorStoreError):
    """The query or document vector does not match the stored collection dimension."""


class EmbeddingModelMismatch(VectorStoreError):
    """The collection was indexed with a different embedding model."""


@dataclass(frozen=True)
class VectorMatch:
    id: str
    document: str
    metadata: dict
    distance: float


@dataclass(frozen=True)
class VectorSearchResult:
    collection_found: bool
    collection_count: int
    matches: list[VectorMatch]


class ChromaVectorStore:
    def __init__(
        self,
        persist_directory: str,
        collection_name: str,
        *,
        client=None,
        embedding_model: str | None = None,
    ):
        self.persist_directory = persist_directory
        self.collection_name = collection_name
        self.embedding_model = embedding_model
        self._client = client
        self._collection = None

    def _get_client(self):
        if self._client is None:
            try:
                import chromadb

                Path(self.persist_directory).mkdir(parents=True, exist_ok=True)
                self._client = chromadb.PersistentClient(path=self.persist_directory)
            except Exception as exc:
                log.error("ChromaDB client initialization failed (%s)", type(exc).__name__)
                raise VectorStoreError("Could not initialize the persistent ChromaDB client.") from None
        return self._client

    @staticmethod
    def _collection_names(client) -> set[str]:
        try:
            items = client.list_collections()
            return {item.name if hasattr(item, "name") else str(item) for item in items}
        except Exception as exc:
            log.error("ChromaDB collection listing failed (%s)", type(exc).__name__)
            raise VectorStoreError("Could not list ChromaDB collections.") from None

    def _get_collection(self, *, create: bool):
        if self._collection is not None:
            return self._collection
        client = self._get_client()
        try:
            if create:
                collection = client.get_or_create_collection(
                    name=self.collection_name,
                    metadata={"hnsw:space": "cosine"},
                    embedding_function=None,
                )
            else:
                if self.collection_name not in self._collection_names(client):
                    return None
                collection = client.get_collection(
                    name=self.collection_name,
                    embedding_function=None,
                )
        except Exception as exc:
            log.error("ChromaDB collection access failed (%s)", type(exc).__name__)
            raise VectorStoreError("Could not access the policy vector collection.") from None

        metadata = collection.metadata or {}
        if metadata.get("hnsw:space") not in (None, "cosine"):
            raise VectorStoreError("The policy collection must use cosine distance; re-create and re-ingest it.")
        self._collection = collection
        return collection

    def create_collection(self):
        """Create the configured persistent collection if it does not exist."""
        return self._get_collection(create=True)

    def get_collection(self):
        """Return the existing collection or raise a typed missing-collection error."""
        collection = self._get_collection(create=False)
        if collection is None:
            raise CollectionNotFoundError("The policy collection has not been ingested yet.")
        return collection

    def _check_embedding_metadata(self, collection, dimension: int) -> None:
        try:
            count = collection.count()
            if not count:
                return
            first = collection.get(limit=1, include=["metadatas"])
            metadata = (first["metadatas"] or [{}])[0] or {}
            stored_model = metadata.get("embedding_model")
            stored_dimension = metadata.get("embedding_dimension")

            if stored_model and self.embedding_model and stored_model != self.embedding_model:
                raise EmbeddingModelMismatch(
                    "The policy collection uses a different embedding model; use a new collection and re-ingest."
                )
            if stored_dimension is not None and int(stored_dimension) != dimension:
                raise EmbeddingDimensionMismatch(
                    f"Collection dimension is {stored_dimension}; supplied embedding dimension is {dimension}."
                )
            if stored_dimension is None or (self.embedding_model and not stored_model):
                raise EmbeddingModelMismatch(
                    "The existing policy collection has no embedding metadata; re-ingest it into a new collection."
                )
        except (EmbeddingDimensionMismatch, EmbeddingModelMismatch):
            raise
        except Exception as exc:
            log.error("ChromaDB embedding metadata check failed (%s)", type(exc).__name__)
            raise VectorStoreError("Could not validate policy collection embedding metadata.") from None

    def upsert_chunks(self, chunks: list, embeddings: list[list[float]]) -> dict:
        if not chunks:
            raise ValueError("chunks must not be empty")
        if len(chunks) != len(embeddings):
            raise ValueError("chunk and embedding counts must match")
        source = chunks[0].source
        if any(chunk.source != source for chunk in chunks):
            raise ValueError("a single upsert must contain chunks from one source document")
        dimensions = {len(vector) for vector in embeddings}
        if len(dimensions) != 1 or not dimensions or 0 in dimensions:
            raise ValueError("all embeddings must have the same non-zero dimension")
        dimension = dimensions.pop()
        if any(not math.isfinite(float(value)) for vector in embeddings for value in vector):
            raise ValueError("embeddings must contain only finite numbers")

        collection = self._get_collection(create=True)
        self._check_embedding_metadata(collection, dimension)
        try:
            metadatas = []
            for chunk in chunks:
                metadata = chunk.metadata()
                metadata["embedding_dimension"] = dimension
                if self.embedding_model:
                    metadata["embedding_model"] = self.embedding_model
                metadatas.append(metadata)
            collection.upsert(
                ids=[chunk.id for chunk in chunks],
                documents=[chunk.text for chunk in chunks],
                metadatas=metadatas,
                embeddings=embeddings,
            )
            previous = collection.get(where={"source": source}, include=["metadatas"])
            keep = {chunk.id for chunk in chunks}
            stale = [chunk_id for chunk_id in previous["ids"] if chunk_id not in keep]
            if stale:
                collection.delete(ids=stale)
            return self.stats()
        except VectorStoreError:
            raise
        except Exception as exc:
            log.error("ChromaDB policy upsert failed (%s)", type(exc).__name__)
            raise VectorStoreError("Could not write policy chunks to ChromaDB.") from None

    def search(
        self,
        query_embedding: list[float],
        *,
        top_k: int,
        where: dict | None = None,
    ) -> VectorSearchResult:
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be positive")
        if not query_embedding or any(not math.isfinite(float(value)) for value in query_embedding):
            raise ValueError("query_embedding must contain finite values")
        collection = self._get_collection(create=False)
        if collection is None:
            return VectorSearchResult(False, 0, [])
        try:
            count = collection.count()
        except Exception as exc:
            log.error("ChromaDB collection count failed (%s)", type(exc).__name__)
            raise VectorStoreError("Could not read the policy collection size.") from None
        if count == 0:
            return VectorSearchResult(True, 0, [])
        self._check_embedding_metadata(collection, len(query_embedding))
        try:
            result = collection.query(
                query_embeddings=[query_embedding],
                n_results=min(top_k, count),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
            ids = result["ids"][0]
            documents = result["documents"][0]
            metadatas = result["metadatas"][0]
            distances = result["distances"][0]
            matches = [
                VectorMatch(
                    id=chunk_id,
                    document=document,
                    metadata=metadata or {},
                    distance=float(distance),
                )
                for chunk_id, document, metadata, distance in zip(ids, documents, metadatas, distances)
            ]
            return VectorSearchResult(True, count, matches)
        except VectorStoreError:
            raise
        except Exception as exc:
            log.error("ChromaDB policy search failed (%s)", type(exc).__name__)
            raise VectorStoreError("Could not search the policy vector collection.") from None

    def stats(self) -> dict:
        collection = self._get_collection(create=False)
        if collection is None:
            return {"collection": self.collection_name, "exists": False, "count": 0}
        try:
            return {"collection": self.collection_name, "exists": True, "count": collection.count()}
        except Exception as exc:
            log.error("ChromaDB statistics failed (%s)", type(exc).__name__)
            raise VectorStoreError("Could not read policy collection statistics.") from None


@lru_cache(maxsize=4)
def get_vector_store(
    persist_directory: str,
    collection_name: str,
    embedding_model: str | None = None,
) -> ChromaVectorStore:
    """Return one persistent client/collection adapter per storage configuration."""
    return ChromaVectorStore(persist_directory, collection_name, embedding_model=embedding_model)
