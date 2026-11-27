import pytest

from app.services.vector_store import VectorMatch, VectorSearchResult, VectorStoreError
from app.services.policy_retriever import PolicyRetriever, RetrievalResult


class FakeEmbedder:
    def __init__(self):
        self.queries = []

    def embed(self, texts):
        self.queries.extend(texts)
        return [[1.0, 0.0, 0.0] for _ in texts]


class FakeVectorStore:
    def __init__(self, result=None, error=None):
        self.result = result or VectorSearchResult(False, 0, [])
        self.error = error
        self.calls = []

    def stats(self):
        if self.error:
            raise self.error
        return {
            "collection": "return_policy",
            "exists": self.result.collection_found,
            "count": self.result.collection_count,
        }

    def search(self, vector, *, top_k, where=None):
        self.calls.append({"vector": vector, "top_k": top_k, "where": where})
        if self.error:
            raise self.error
        return self.result


def _match(section, distance, index=0):
    metadata = {"source": "return_policy.md", "section_title": section, "chunk_index": index}
    return VectorMatch(
        id=f"chunk-{index}",
        document=f"Section: {section}\n\nPolicy text for {section}.",
        metadata=metadata,
        distance=distance,
    )


def test_relevant_retrieval_returns_context_and_source_metadata():
    embedder = FakeEmbedder()
    store = FakeVectorStore(VectorSearchResult(True, 1, [_match("Books", 0.12)]))
    retriever = PolicyRetriever(embedder, store, top_k=3, relevance_threshold=0.5)

    result = retriever.retrieve("How many days for books?")

    assert result.status == "relevant" and result.has_context
    assert result.chunks[0].source == "return_policy.md"
    assert result.chunks[0].section_title == "Books"
    assert result.chunks[0].similarity == pytest.approx(0.88)
    assert result.to_dict()["chunks"][0]["metadata"]["section_title"] == "Books"
    assert embedder.queries == ["How many days for books?"]


def test_top_k_and_metadata_filter_are_forwarded():
    store = FakeVectorStore(VectorSearchResult(True, 5, [_match("Electronics", 0.1)]))
    retriever = PolicyRetriever(FakeEmbedder(), store, top_k=3, relevance_threshold=0.3)

    result = retriever.retrieve("headphone returns", top_k=1, where={"source": "return_policy.md"})

    assert result.has_context
    assert store.calls[0]["top_k"] == 1
    assert store.calls[0]["where"] == {"source": "return_policy.md"}


def test_irrelevant_results_below_threshold_return_explicit_no_context():
    store = FakeVectorStore(VectorSearchResult(True, 1, [_match("General", 0.95)]))
    result = PolicyRetriever(FakeEmbedder(), store, top_k=2, relevance_threshold=0.3).retrieve("unrelated query")

    assert result.status == "no_relevant_context"
    assert result.reason == "below_relevance_threshold"
    assert result.chunks == ()


@pytest.mark.parametrize(
    ("search_result", "reason"),
    [
        (VectorSearchResult(False, 0, []), "collection_missing"),
        (VectorSearchResult(True, 0, []), "empty_collection"),
    ],
)
def test_missing_or_empty_collection_returns_explicit_no_context(search_result, reason):
    result = PolicyRetriever(
        FakeEmbedder(), FakeVectorStore(search_result), top_k=3, relevance_threshold=0.3
    ).retrieve("return policy")

    assert result.status == "no_relevant_context" and result.reason == reason


def test_empty_query_does_not_call_embedder_or_store():
    embedder = FakeEmbedder()
    store = FakeVectorStore()
    result = PolicyRetriever(embedder, store, top_k=3, relevance_threshold=0.3).retrieve("   ")

    assert result.reason == "empty_query"
    assert embedder.queries == [] and store.calls == []


def test_missing_collection_does_not_load_or_download_embedding_model():
    embedder = FakeEmbedder()
    store = FakeVectorStore(VectorSearchResult(False, 0, []))

    result = PolicyRetriever(embedder, store, top_k=3, relevance_threshold=0.3).retrieve("return policy")

    assert result.reason == "collection_missing"
    assert embedder.queries == [] and store.calls == []


def test_vector_store_failures_are_not_silently_returned_as_no_context():
    store = FakeVectorStore(error=VectorStoreError("storage unavailable"))
    retriever = PolicyRetriever(FakeEmbedder(), store, top_k=3, relevance_threshold=0.3)

    with pytest.raises(VectorStoreError, match="storage unavailable"):
        retriever.retrieve("return policy")
