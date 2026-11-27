from app import ingest_policy as cli
from app.services.embeddings import EmbeddingError


class FakeEmbedder:
    def __init__(self):
        self.inputs = []

    def embed(self, texts):
        self.inputs = texts
        return [[1.0, 0.0] for _ in texts]


class FakeStore:
    def __init__(self):
        self.chunks = []

    def upsert_chunks(self, chunks, _vectors):
        self.chunks = chunks
        return {"collection": "return_policy", "count": len(chunks)}

    def stats(self):
        return {"collection": "return_policy", "exists": True, "count": len(self.chunks)}


def test_ingestion_uses_document_chunks_and_reports_success(tmp_path, monkeypatch, capsys):
    policy_path = tmp_path / "policy.md"
    policy_path.write_text("## Books\nBooks can be returned within ten days.", encoding="utf-8")
    embedder, store = FakeEmbedder(), FakeStore()
    monkeypatch.setattr(cli, "get_embedder", lambda *_args: embedder)
    monkeypatch.setattr(cli, "get_vector_store", lambda *_args: store)

    assert cli.main(["--policy-file", str(policy_path)]) == 0

    assert len(embedder.inputs) == len(store.chunks) == 1
    assert "Ingested 1 chunks" in capsys.readouterr().out


def test_stats_command_does_not_load_embedding_model(monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_vector_store", lambda *_args: FakeStore())
    monkeypatch.setattr(cli, "get_embedder", lambda *_args: (_ for _ in ()).throw(AssertionError("model loaded")))

    assert cli.main(["--stats"]) == 0
    assert "Stored chunks: 0" in capsys.readouterr().out


def test_cli_reports_embedding_failure_and_returns_nonzero(tmp_path, monkeypatch, capsys):
    policy_path = tmp_path / "policy.md"
    policy_path.write_text("## Books\nBooks can be returned.", encoding="utf-8")
    monkeypatch.setattr(
        cli,
        "get_embedder",
        lambda *_args: type("FailedEmbedder", (), {
            "embed": lambda _self, _texts: (_ for _ in ()).throw(EmbeddingError("model unavailable"))
        })(),
    )
    monkeypatch.setattr(cli, "get_vector_store", lambda *_args: FakeStore())

    assert cli.main(["--policy-file", str(policy_path)]) == 1
    assert "Policy ingestion failed: model unavailable" in capsys.readouterr().err
