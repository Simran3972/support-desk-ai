import os
from pathlib import Path

import pytest

from app.config import settings
from app.services.embeddings import SentenceTransformerEmbedder
from app.services.policy_documents import chunk_policy_document, load_policy_document
from app.services.policy_retriever import PolicyRetriever
from app.services.vector_store import ChromaVectorStore

MODEL_CACHE = Path(settings.embedding_cache_directory)
MODEL_SNAPSHOT_DIR = (
    MODEL_CACHE
    / "models--sentence-transformers--all-MiniLM-L6-v2"
    / "snapshots"
)


def _local_model_available() -> bool:
    return MODEL_SNAPSHOT_DIR.exists() and any(path.is_dir() for path in MODEL_SNAPSHOT_DIR.iterdir())


@pytest.mark.skipif(
    os.getenv("RUN_RAG_INTEGRATION") != "1",
    reason="set RUN_RAG_INTEGRATION=1 to run the real local-model/Chroma integration test",
)
@pytest.mark.skipif(
    not _local_model_available(),
    reason="all-MiniLM-L6-v2 is not present in EMBEDDING_CACHE_DIRECTORY",
)
def test_real_local_embedding_and_temporary_chroma_end_to_end(tmp_path):
    from sentence_transformers import SentenceTransformer

    def load_local_model(model_name, *, cache_folder, local_files_only):
        return SentenceTransformer(
            model_name,
            cache_folder=cache_folder,
            local_files_only=local_files_only,
        )

    embedder = SentenceTransformerEmbedder(
        settings.embedding_model,
        str(MODEL_CACHE),
        model_loader=load_local_model,
        local_files_only=True,
    )
    document = load_policy_document()
    chunks = chunk_policy_document(document, chunk_size=600, chunk_overlap=90)
    vectors = embedder.embed([chunk.text for chunk in chunks])
    assert embedder.dimension == 384
    assert all(len(vector) == 384 for vector in vectors)

    store = ChromaVectorStore(
        str(tmp_path / "chroma"),
        "integration_policy",
        embedding_model=settings.embedding_model,
    )
    store.upsert_chunks(chunks, vectors)
    retriever = PolicyRetriever(embedder, store, top_k=3, relevance_threshold=0.1)

    result = retriever.retrieve("How many days do I have to return headphones?")

    assert result.has_context
    assert any(chunk.section_title.casefold() == "electronics" for chunk in result.chunks)
