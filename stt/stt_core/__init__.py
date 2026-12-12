"""stt_core - 폐쇄망용 실시간 한국어 STT (화면용 sherpa-onnx 초안 + 확정용 faster-whisper)

  화면 표시는 sherpa-onnx(스트리밍, 빠른 속도)로 한다.
  같은 구간을 faster-whisper가 다시 감지하여 "확정(final)" 문장으로 내보낸다.
  근거 카드 / 충돌 감지 / 결정 이력 등 핵심 기능은 확정(final) 문장만 입력으로 쓴다.

출력 이벤트 (dict, CLI에서는 JSON Lines)
  공통 필드: type, source, meeting_id, utterance_id, speaker(null), start_ms, end_ms, text, confidence

  type        source   의미
  ─────────────────────────────────────────────────────────────────────────────
  partial     sherpa   말하는 중인 임시 문장 (화면용, 계속 갱신, confidence=null)
  draft       sherpa   sherpa가 한 발화를 끝낸 초안. Whisper 확정 전까지 화면에만 사용
  final       whisper  ★ 확정 문장 (정본). confidence=단어 확률 평균.
                       supersedes = 이 확정이 대체한 sherpa 초안의 utterance_id 목록
  drop        sherpa   (늦게 도착한 초안이 이미 확정된 구간과 겹쳐서) 화면에서 지울 초안
  unconfirmed sherpa   Whisper가 이 구간을 확정하지 않음 (소음/환각 필터 등). 화면에서 흐리게 표시

  * utterance_id 는 source 별로 따로 센다. 정본 ID는 source="whisper"인 final의 utterance_id 이다.
  * 정본만 쓰는 쪽은 `type == "final"` 만 읽는다. (partial/draft/drop/unconfirmed 무시).

다른 파트와의 경계: HybridPipeline 의 process / pause / resume / flush / close + on_event(dict) 콜백
"""

from .audio import feed_audio, load_audio, run_mic
from .config import FEED_SAMPLES, FRAME, PREROLL_FRAMES, SR, SherpaConfig, WhisperConfig
from .pipeline import HybridPipeline
from .reconciler import Reconciler, coverage
from .text_guard import TextGuard, load_replacements

__all__ = [
    "HybridPipeline",
    "WhisperConfig",
    "SherpaConfig",
    "Reconciler",
    "coverage",
    "TextGuard",
    "load_replacements",
    "load_audio",
    "feed_audio",
    "run_mic",
    "SR",
    "FRAME",
    "FEED_SAMPLES",
    "PREROLL_FRAMES",
]
