"""두 엔진 + 병합기를 묶은 파이프라인. 다른 파트(UI/검색/요약)와의 경계는 이 클래스와 on_event 콜백이다."""

from typing import Callable

import numpy as np

from .config import SherpaConfig, WhisperConfig
from .reconciler import Reconciler
from .sherpa_engine import SherpaEngine
from .vad import SileroVAD
from .whisper_engine import WhisperEngine
from .whisper_transcriber import WhisperTranscriber


class HybridPipeline:
    def __init__(
        self,
        meeting_id: str,
        wcfg: WhisperConfig,
        scfg: SherpaConfig,
        on_event: Callable[[dict], None],
        transcriber=None,
        vad=None,
        recognizer=None,
        realtime: bool = True,
    ):
        """realtime=False: 파일을 빠르게 밀어 넣는 테스트. 이때는 지연 수치가 의미 없어 리포트에서 생략"""
        self.reconciler = Reconciler(meeting_id, on_event)
        self.sherpa = SherpaEngine(
            scfg, self.reconciler.on_sherpa, recognizer, realtime
        )
        self.whisper = WhisperEngine(
            wcfg,
            transcriber or WhisperTranscriber(wcfg),
            vad or SileroVAD(wcfg),
            self.reconciler.on_whisper,
            self.reconciler.on_whisper_progress,
            realtime,
        )
        self.paused = False

    def process(self, frame: np.ndarray):
        """512샘플(float32, 16kHz, mono) 프레임 하나. 두 엔진에 같은 오디오를 넣는다"""
        self.whisper.process(frame)
        self.sherpa.process(frame)

    def pause(self):
        self.whisper.pause()
        self.sherpa.pause()
        self.paused = True

    def resume(self):
        self.whisper.resume()
        self.sherpa.resume()
        self.paused = False

    def flush(self):
        """종료: 남은 발화를 모두 확정 (Whisper가 끝날 때까지 대기)"""
        self.sherpa.flush()
        self.whisper.flush()
        self.reconciler.finish()

    def close(self):
        self.whisper.close()

    def report(self) -> str:
        return "\n".join(
            [
                f"[sherpa 초안] {self.sherpa.report()}",
                f"[whisper 확정] {self.whisper.report()}",
                f"[병합] {self.reconciler.report()}",
            ]
        )
