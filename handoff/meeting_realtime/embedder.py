"""Realtime text embedder for meeting memory & RAG indexing."""

import os
from pathlib import Path
import threading
import time
from typing import List, Sequence, Union

os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplconfig")

from mediapipe.tasks.python import BaseOptions, retrieval
import numpy as np

from .config import DEFAULT_MODEL_PATH
from .schemas import ChunkInput, EmbedResult, normalize_chunk


class RealtimeEmbedder:
    """Thread-safe MediaPipe UniversalEmbedder wrapper returning list[float] vectors."""

    def __init__(
        self,
        model_path: Union[str, Path] = DEFAULT_MODEL_PATH,
        l2_normalize: bool = True,
    ) -> None:
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Model file not found: {self.model_path}. "
                "Run `python download_model.py` first."
            )

        self._lock = threading.Lock()
        options = retrieval.UniversalEmbedderOptions(
            base_options=BaseOptions(model_asset_path=str(self.model_path)),
            l2_normalize=l2_normalize,
        )
        self._embedder = retrieval.UniversalEmbedder.create_from_options(options)

    def embed(self, chunk: ChunkInput) -> EmbedResult:
        """Embed one STT text chunk into an L2-normalized list[float] vector."""
        item = normalize_chunk(chunk)
        with self._lock:
            if self._embedder is None:
                raise RuntimeError("RealtimeEmbedder is closed.")
            t0 = time.perf_counter()
            res = self._embedder.embed_text(item.text)
            latency_ms = (time.perf_counter() - t0) * 1000

        vec_list: List[float] = [float(x) for x in res.embeddings[0].embedding]
        return EmbedResult(
            text=item.text,
            vector=vec_list,
            dim=len(vec_list),
            latency_ms=round(latency_ms, 2),
            chunk_id=item.chunk_id,
            timestamp=item.timestamp,
            speaker=item.speaker,
        )

    def embed_batch(self, chunks: Sequence[ChunkInput]) -> List[EmbedResult]:
        """Embed multiple chunks sequentially using the loaded model instance."""
        return [self.embed(c) for c in chunks]

    @staticmethod
    def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
        """Compute cosine similarity between two embedding vectors."""
        a = np.asarray(vec_a, dtype=np.float32)
        b = np.asarray(vec_b, dtype=np.float32)
        if a.shape != b.shape:
            raise ValueError(f"Vector dimensions do not match: {a.shape} vs {b.shape}")
        norm_a = float(np.linalg.norm(a))
        norm_b = float(np.linalg.norm(b))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

    def close(self) -> None:
        with self._lock:
            if getattr(self, "_embedder", None) is not None:
                self._embedder.close()
                self._embedder = None

    def __enter__(self) -> "RealtimeEmbedder":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
