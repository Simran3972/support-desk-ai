"""Lazy, process-cached local sentence embeddings."""
import logging
import math
from functools import lru_cache
from pathlib import Path
from typing import Callable

import numpy as np

log = logging.getLogger("rag.embeddings")


class EmbeddingError(Exception):
    """The configured embedding model could not produce a valid vector."""


class SentenceTransformerEmbedder:
    def __init__(
        self,
        model_name: str,
        cache_directory: str,
        *,
        model_loader: Callable | None = None,
        local_files_only: bool = False,
    ):
        self.model_name = model_name
        self.cache_directory = cache_directory
        self._model_loader = model_loader
        self.local_files_only = local_files_only
        self._model = None

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            Path(self.cache_directory).mkdir(parents=True, exist_ok=True)
            if self._model_loader is None:
                from sentence_transformers import SentenceTransformer

                self._model_loader = SentenceTransformer
            self._model = self._model_loader(
                self.model_name,
                cache_folder=self.cache_directory,
                local_files_only=self.local_files_only,
            )
            dimension = self._model.get_embedding_dimension()
            if not isinstance(dimension, int) or dimension < 1:
                raise ValueError("model has no valid embedding dimension")
            return self._model
        except Exception as exc:
            self._model = None
            log.error("embedding model load failed (%s)", type(exc).__name__)
            raise EmbeddingError(f"Could not load embedding model '{self.model_name}'.") from None

    @property
    def dimension(self) -> int:
        return int(self._load_model().get_embedding_dimension())

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("texts must contain non-empty strings")
        try:
            vectors = self._load_model().encode(
                texts,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            matrix = np.asarray(vectors, dtype=np.float32)
            expected_dimension = self.dimension
            if matrix.ndim != 2 or matrix.shape != (len(texts), expected_dimension):
                raise ValueError("embedding output has an unexpected shape")
            if not np.isfinite(matrix).all():
                raise ValueError("embedding output contains non-finite values")
            return matrix.astype(float).tolist()
        except EmbeddingError:
            raise
        except Exception as exc:
            log.error("embedding generation failed (%s)", type(exc).__name__)
            raise EmbeddingError(f"Could not generate embeddings with '{self.model_name}'.") from None


@lru_cache(maxsize=4)
def get_embedder(
    model_name: str,
    cache_directory: str,
    local_files_only: bool = False,
) -> SentenceTransformerEmbedder:
    """Return one lazy embedder per model/cache configuration."""
    return SentenceTransformerEmbedder(model_name, cache_directory, local_files_only=local_files_only)
