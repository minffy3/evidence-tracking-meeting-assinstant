"""VAD로 발화를 자르고, 끝난 발화를 백그라운드 스레드에서 전사해 final 이벤트를 내보낸다"""

import queue
import threading
import time
import traceback
from collections import deque
from typing import Callable

import numpy as np

from .config import FRAME, PREROLL_FRAMES, SR, WhisperConfig
from .stats import percentile


class WhisperEngine:
    """VAD로 발화를 자르고, 끝난 발화만 Whisper로 전사해 final 을 내보낸다 (partial 없음)."""

    def __init__(
        self,
        cfg: WhisperConfig,
        transcriber,
        vad,
        on_final: Callable[[dict], None],
        on_progress: Callable[[int], None],
        realtime: bool = True,
    ):
        self.cfg, self.transcribe, self.vad, self.realtime = (
            cfg,
            transcriber,
            vad,
            realtime,
        )
        self.on_final, self.on_progress = on_final, on_progress
        self.vad.reset()

        self.pos = 0  # 지금까지 받은 샘플 수 (회의 시간축)
        self.vad_base = 0  # VAD 샘플 인덱스 -> 회의 시간축 변환용 오프셋
        self.preroll: deque = deque(maxlen=PREROLL_FRAMES)
        self.speaking = False
        self.paused = False
        self.buf: list = []
        self.utt_id = 0
        self.utt_start = 0

        self.jobs: queue.Queue = queue.Queue()
        self.latencies: list = []  # 발화 종료 → final 방출 (대기열 포함)
        self.audio_s = 0.0
        self.compute_s = 0.0
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    # ── 입력 ──
    def process(self, frame: np.ndarray):
        """512샘플(float32, 16kHz, mono) 프레임 하나를 처리"""
        if self.paused:
            self.pos += FRAME
            return
        cur_end = self.pos + FRAME
        self.preroll.append((self.pos, frame))
        ev = self.vad(frame)

        if ev and "start" in ev and not self.speaking:
            self._begin(ev["start"] + self.vad_base)
        elif self.speaking:
            self.buf.append(frame)

        if ev and "end" in ev and self.speaking:
            self._finalize(ev["end"] + self.vad_base)
        elif self.speaking and len(self.buf) * FRAME / SR >= self.cfg.max_utterance_s:
            self._finalize(cur_end)  # 너무 길면 강제로 끊고 바로 이어서 새 발화 시작
            self._begin(cur_end, with_preroll=False)
        self.pos = cur_end

    def pause(self):
        """녹음 일시정지 (민감 구간). 진행 중인 발화는 확정 처리"""
        if self.speaking:
            self._finalize(self.pos)
        self.paused = True

    def resume(self):
        self.vad.reset()
        self.vad_base = self.pos
        self.preroll.clear()
        self.paused = False

    def flush(self):
        """종료 시: 남은 발화를 확정하고 모든 작업이 끝날 때까지 대기"""
        if self.speaking:
            self._finalize(self.pos)
        self.jobs.join()

    def close(self, timeout: float = 30.0):
        """대기 중인 작업은 버리고 워커를 끝낸다 (진행 중인 전사 하나는 끝날 때까지 기다림)"""
        try:
            while True:
                self.jobs.get_nowait()
                self.jobs.task_done()
        except queue.Empty:
            pass
        self.jobs.put(None)
        self._thread.join(timeout)

    # ── 상태 전이 ──
    def _begin(self, start_sample: int, with_preroll: bool = True):
        self.utt_id += 1
        self.utt_start = max(0, start_sample)
        if with_preroll:  # 현재 프레임은 preroll 마지막에 이미 들어 있음
            self.buf = [f for (s, f) in self.preroll if s + FRAME > self.utt_start]
        else:
            self.buf = []
        self.speaking = True

    def _finalize(self, end_sample: int):
        audio = np.concatenate(self.buf) if self.buf else np.zeros(0, np.float32)
        self.jobs.put(
            (self.utt_id, self.utt_start // 16, end_sample // 16, audio, time.time())
        )
        self.speaking = False
        self.buf = []

    # ── 전사 워커 (이벤트 방출은 여기서만 일어난다. 순서 보장) ──
    def _worker(self):
        while True:
            job = self.jobs.get()
            if job is None:
                self.jobs.task_done()
                return
            uid, s_ms, e_ms, audio, t_enq = job
            try:
                if len(audio) >= SR * 0.2:
                    t0 = time.time()
                    text, conf, discard = self.transcribe(audio)
                    self.compute_s += time.time() - t0
                    self.audio_s += len(audio) / SR
                    if not discard and text:
                        self.latencies.append(time.time() - t_enq)
                        self.on_final(
                            {
                                "type": "final",
                                "utterance_id": uid,
                                "start_ms": int(s_ms),
                                "end_ms": int(e_ms),
                                "text": text,
                                "confidence": None if conf is None else round(conf, 2),
                            }
                        )
                self.on_progress(int(e_ms))  # 버려진 발화여도 처리한 구간을 알림
            except Exception:
                traceback.print_exc()
            finally:
                self.jobs.task_done()

    def report(self) -> str:
        if not self.latencies:
            return "final 없음"
        lat = sorted(self.latencies)
        rtf = self.compute_s / self.audio_s if self.audio_s else float("nan")
        drop = getattr(self.transcribe, "dropped", None)
        extra = (
            (" | 버린 발화 " + ", ".join(f"{k} {v}" for k, v in drop.items()))
            if drop
            else ""
        )
        if not self.realtime:
            return f"final {len(lat)}건 | 전사 RTF={rtf:.2f}{extra} | (실시간 속도가 아니라 지연은 생략)"
        return (
            f"final {len(lat)}건 | 종료 후 확정까지 p50={percentile(lat, 0.5):.2f}s "
            f"p95={percentile(lat, 0.95):.2f}s max={lat[-1]:.2f}s | 전사 RTF={rtf:.2f}{extra}"
        )
