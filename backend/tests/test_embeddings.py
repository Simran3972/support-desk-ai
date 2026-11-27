import numpy as np
import pytest

from app.services.embeddings import EmbeddingError, SentenceTransformerEmbedder


class FakeModel:
    def get_embedding_dimension(self):
        return 3

    def encode(self, texts, **_kwargs):
        return np.tile(np.array([[0.1, 0.2, 0.3]], dtype=np.float32), (len(texts), 1))


def test_empty_input_does_not_load_model(tmp_path):
    calls = []
    embedder = SentenceTransformerEmbedder(
        "test-model", str(tmp_path), model_loader=lambda *_args, **_kwargs: calls.append(True)
    )

    assert embedder.embed([]) == []
    assert calls == []


def test_embeddings_have_expected_shape_and_dimension(tmp_path):
    loaded = []

    def loader(*_args, **_kwargs):
        loaded.append(True)
        return FakeModel()

    embedder = SentenceTransformerEmbedder("test-model", str(tmp_path), model_loader=loader)

    vectors = embedder.embed(["books return window", "damaged item"])
    embedder.embed(["another query"])

    assert len(vectors) == 2 and all(len(vector) == 3 for vector in vectors)
    assert embedder.dimension == 3
    assert len(loaded) == 1


def test_query_embedder_can_require_local_weights(tmp_path):
    kwargs = {}
    embedder = SentenceTransformerEmbedder(
        "test-model",
        str(tmp_path),
        model_loader=lambda *_args, **options: (kwargs.update(options) or FakeModel()),
        local_files_only=True,
    )

    embedder.embed(["return window"])

    assert kwargs["local_files_only"] is True


def test_model_loading_failure_is_explicit_and_does_not_leak_details(tmp_path, caplog):
    embedder = SentenceTransformerEmbedder(
        "test-model",
        str(tmp_path),
        model_loader=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("private path")),
    )

    with pytest.raises(EmbeddingError, match="Could not load embedding model"):
        embedder.embed(["return window"])

    assert "private path" not in str(caplog.text)
    assert "RuntimeError" in caplog.text


def test_invalid_embedding_output_shape_fails_clearly(tmp_path):
    class WrongShape(FakeModel):
        def encode(self, _texts, **_kwargs):
            return np.array([0.1, 0.2, 0.3], dtype=np.float32)

    embedder = SentenceTransformerEmbedder("test-model", str(tmp_path), model_loader=lambda *_a, **_k: WrongShape())

    with pytest.raises(EmbeddingError, match="Could not generate embeddings"):
        embedder.embed(["return window"])
