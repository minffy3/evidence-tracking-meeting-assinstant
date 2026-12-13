"""Realtime Korean embedding & lightweight LLM-gating package for meeting integration.

최소 사용법:
    from meeting_realtime import RealtimeEmbedder, RealtimeJudge, TranscriptChunk

    # 1) 서버/파이프라인 시작 시 1회 초기화 후 재사용
    embedder = RealtimeEmbedder()
    judge = RealtimeJudge()  # 기본: B3(5조건, threshold=0.40) + context_mode="auto"

    # 2) 회의 기억/RAG 경로: STT 청크 임베딩 (vector: list[float], 768차원)
    chunk = TranscriptChunk(text="지난 회의에서 예산을 얼마로 결정했죠?", chunk_id="C-01", speaker="김팀장")
    emb = embedder.embed(chunk)          # emb.vector -> list[float]
    # embedder.embed_batch([...])        # 다건 임베딩
    # RealtimeEmbedder.cosine_similarity(vec_a, vec_b)

    # 3) 실시간 판단 경로: 로컬 LLM + RAG 호출 여부 판별
    res = judge.judge(chunk)             # res.should_analyze (True/False), res.decision ("ANALYZE"/"SKIP")
    # judge.judge(chunk, prev_texts=[...])  # 외부 맥락 직접 주입 가능
    # judge.reset()                      # 새 회의 시작 시 내부 최근 3개 맥락 버퍼 초기화

    # 4) 종료 시 리소스 해제 (또는 with 문 사용)
    embedder.close()
    judge.close()
"""

from .embedder import RealtimeEmbedder
from .judge import RealtimeJudge
from .schemas import EmbedResult, JudgeResult, TranscriptChunk

__all__ = [
    "RealtimeEmbedder",
    "RealtimeJudge",
    "TranscriptChunk",
    "EmbedResult",
    "JudgeResult",
]
