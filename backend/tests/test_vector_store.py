import chromadb
import pytest

from app.services.policy_documents import PolicyChunk
from app.services.vector_store import (
    ChromaVectorStore,
    CollectionNotFoundError,
    EmbeddingDimensionMismatch,
    EmbeddingModelMismatch,
)


def _chunk(chunk_id, text, section="General", source="return_policy.md"):
    return PolicyChunk(
        id=chunk_id,
        text=text,
        source=source,
        section_title=section,
        chunk_index=0,
        content_hash=f"content-{chunk_id}",
        document_hash="document-v1",
    )


def _store(path, name="policy"):
    return ChromaVectorStore(
        str(path),
        name,
        client=chromadb.PersistentClient(path=str(path)),
        embedding_model="test-embedding-model",
    )


def test_collection_is_created_and_stats_are_reported(tmp_path):
    store = _store(tmp_path)

    assert store.stats() == {"collection": "policy", "exists": False, "count": 0}
    with pytest.raises(CollectionNotFoundError):
        store.get_collection()
    collection = store.create_collection()

    assert collection.name == "policy"
    assert store.stats() == {"collection": "policy", "exists": True, "count": 0}


def test_upsert_is_duplicate_safe_and_persistent(tmp_path):
    store = _store(tmp_path)
    chunk = _chunk("chunk-1", "Books may be returned within ten days.", "Books")

    first = store.upsert_chunks([chunk], [[1.0, 0.0, 0.0]])
    second = store.upsert_chunks([chunk], [[1.0, 0.0, 0.0]])
    reopened = ChromaVectorStore(str(tmp_path), "policy", embedding_model="test-embedding-model")

    assert first["count"] == second["count"] == 1
    assert reopened.stats()["count"] == 1
    assert reopened.get_collection().get(ids=["chunk-1"])["documents"] == [chunk.text]
    assert reopened.get_collection().metadata["hnsw:space"] == "cosine"


def test_reingestion_removes_stale_chunks_for_the_same_source(tmp_path):
    store = _store(tmp_path)
    store.upsert_chunks(
        [_chunk("old", "Old wording"), _chunk("keep", "Current wording")],
        [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
    )

    stats = store.upsert_chunks([_chunk("keep", "Current wording")], [[0.0, 1.0, 0.0]])

    assert stats["count"] == 1
    assert store.get_collection().get()["ids"] == ["keep"]


def test_similarity_search_and_metadata_filter(tmp_path):
    store = _store(tmp_path)
    store.upsert_chunks(
        [_chunk("books", "Books return policy", "Books"), _chunk("grocery", "Grocery damage policy", "Grocery")],
        [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
    )

    result = store.search([0.95, 0.05, 0.0], top_k=2, where={"section_title": "Grocery"})

    assert result.collection_found and result.collection_count == 2
    assert len(result.matches) == 1
    assert result.matches[0].metadata["section_title"] == "Grocery"


def test_empty_collection_and_missing_persistence_directory_are_safe(tmp_path):
    missing_directory = tmp_path / "new" / "chroma"
    store = ChromaVectorStore(str(missing_directory), "policy", embedding_model="test-embedding-model")

    assert store.search([1.0, 0.0], top_k=2).collection_found is False
    assert missing_directory.exists()
    store.create_collection()
    empty = store.search([1.0, 0.0], top_k=2)
    assert empty.collection_found is True and empty.collection_count == 0 and empty.matches == []


def test_embedding_dimension_and_model_mismatches_are_explicit(tmp_path):
    store = _store(tmp_path)
    store.upsert_chunks([_chunk("chunk-1", "Policy text")], [[1.0, 0.0, 0.0]])

    with pytest.raises(EmbeddingDimensionMismatch):
        store.search([1.0, 0.0], top_k=1)

    wrong_model = ChromaVectorStore(
        str(tmp_path),
        "policy",
        client=chromadb.PersistentClient(path=str(tmp_path)),
        embedding_model="another-model",
    )
    with pytest.raises(EmbeddingModelMismatch):
        wrong_model.search([1.0, 0.0, 0.0], top_k=1)


def test_upserting_updated_document_deletes_old_content(tmp_path):
    store = _store(tmp_path)
    store.upsert_chunks([_chunk("v1", "Old policy wording")], [[1.0, 0.0, 0.0]])
    store.upsert_chunks([_chunk("v2", "Updated policy wording")], [[0.0, 1.0, 0.0]])

    assert store.get_collection().get()["ids"] == ["v2"]
