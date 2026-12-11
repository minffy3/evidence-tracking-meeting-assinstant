"""Input/output dataclasses for realtime embedding and lightweight gating."""

from dataclasses import dataclass
from typing import Dict, List, Optional, Union


@dataclass
class TranscriptChunk:
    """Chunked STT utterance passed from the speech/chunking stage."""

    text: str
    chunk_id: Optional[str] = None
    timestamp: Optional[str] = None
    speaker: Optional[str] = None


@dataclass
class EmbedResult:
    """Output of RealtimeEmbedder for vector storage and RAG retrieval."""

    text: str
    vector: List[float]
    dim: int
    latency_ms: float
    chunk_id: Optional[str] = None
    timestamp: Optional[str] = None
    speaker: Optional[str] = None


@dataclass
class JudgeResult:
    """Output of RealtimeJudge for LLM invocation gating."""

    text: str
    should_analyze: bool
    decision: str  # "ANALYZE" or "SKIP"
    max_probability: float
    condition_probs: Dict[str, float]
    triggered_conditions: List[str]
    used_context: str  # "c0" or "c1"
    context_reason: str
    latency_ms: float
    utterance_type: Optional[str] = None
    utterance_type_probs: Optional[Dict[str, float]] = None
    chunk_id: Optional[str] = None
    timestamp: Optional[str] = None
    speaker: Optional[str] = None


ChunkInput = Union[str, TranscriptChunk]


def normalize_chunk(chunk: ChunkInput) -> TranscriptChunk:
    """Normalize raw string or TranscriptChunk and validate non-empty text."""
    if isinstance(chunk, TranscriptChunk):
        text = chunk.text.strip()
        if not text:
            raise ValueError("TranscriptChunk.text must not be empty.")
        return TranscriptChunk(
            text=text,
            chunk_id=chunk.chunk_id,
            timestamp=chunk.timestamp,
            speaker=chunk.speaker,
        )
    if isinstance(chunk, str):
        text = chunk.strip()
        if not text:
            raise ValueError("Input text must not be empty.")
        return TranscriptChunk(text=text)
    raise TypeError(f"Expected str or TranscriptChunk, got {type(chunk).__name__}")
