"""Explicit policy-index ingestion: python -m app.ingest_policy [--stats]."""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from .config import settings
from .services.embeddings import EmbeddingError, get_embedder
from .services.policy_documents import (
    POLICY_FILE,
    PolicyDocumentError,
    chunk_policy_document,
    load_policy_document,
)
from .services.vector_store import VectorStoreError, get_vector_store


@dataclass(frozen=True)
class IngestionReport:
    source: str
    document_hash: str
    chunks_ingested: int
    collection: str
    collection_count: int


def ingest_policy(path: str | Path = POLICY_FILE) -> IngestionReport:
    document = load_policy_document(path)
    chunks = chunk_policy_document(
        document,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    if not chunks:
        raise PolicyDocumentError("The policy document is empty; the existing index was not changed.")

    embedder = get_embedder(settings.embedding_model, settings.embedding_cache_directory)
    vectors = embedder.embed([chunk.text for chunk in chunks])
    store = get_vector_store(
        settings.chroma_persist_directory,
        settings.chroma_collection_name,
        settings.embedding_model,
    )
    stats = store.upsert_chunks(chunks, vectors)
    return IngestionReport(
        source=document.source,
        document_hash=document.content_hash,
        chunks_ingested=len(chunks),
        collection=stats["collection"],
        collection_count=stats["count"],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest the return policy into persistent ChromaDB.")
    parser.add_argument("--policy-file", type=Path, default=POLICY_FILE, help="Markdown policy file to ingest")
    parser.add_argument("--stats", action="store_true", help="show collection statistics without loading a model")
    args = parser.parse_args(argv)
    try:
        store = get_vector_store(
            settings.chroma_persist_directory,
            settings.chroma_collection_name,
            settings.embedding_model,
        )
        if args.stats:
            stats = store.stats()
            print(f"Collection: {stats['collection']}")
            print(f"Exists: {'yes' if stats['exists'] else 'no'}")
            print(f"Stored chunks: {stats['count']}")
            return 0

        report = ingest_policy(args.policy_file)
        print(f"Ingested {report.chunks_ingested} chunks from {report.source}.")
        print(f"Document version: {report.document_hash}")
        print(f"Collection '{report.collection}' now contains {report.collection_count} chunks.")
        return 0
    except (EmbeddingError, PolicyDocumentError, VectorStoreError, ValueError) as exc:
        print(f"Policy ingestion failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
