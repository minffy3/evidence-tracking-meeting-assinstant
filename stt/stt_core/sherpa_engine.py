"""sherpa-onnx 스트리밍 엔진: 말하는 동안 partial, 말이 끝나면 초안(final)을 내보낸다"""

import math
import sys
import time
from types import SimpleNamespace
from typing import Callable, Optional

import numpy as np

from .config import SR, SherpaConfig
from .sherpa_model import build_recognizer
from .stats import percentile


class SherpaEngine:
    """스트리밍 모델. 100ms마다 글자가 갱신되고, endpoint(말 끝 감지)에서 초안(final)을 확정한다."""

    def __init__(
        self,
        cfg: SherpaConfig,
        on_event: Callable[[dict], None],
        recognizer=None,
        realtime: bool = True,
    ):
        self.cfg, self.on_event, self.realtime = cfg, on_event, realtime
        self.rec = recognizer or build_recognizer(cfg)
        self.stream = self.rec.create_stream()

        self.feed_n = max(160, int(cfg.feed_samples))
        self.recv = 0  # 받은 총 샘플 수
        self.fed = 0  # 마지막 reset 이후 모델에 넣은 샘플 수
        self.base_ms = 0.0  # 마지막 reset 시점의 회의 시간(ms)
        self.pend: list = []
        self.pend_n = 0
        self.t0: Optional[float] = None

        self.utt_id = 0
        self.in_utt = False
        self.utt_start = 0.0
        self.last_text = ""
        self.last_emit = 0.0
        self.paused = False

        self.final_wait: list = []  # 말 끝: 초안 확정 (무음 대기 포함)
        self.char_model: list = []  # 글자 지연(모델): 마지막 글자를 말한 시점부터 모델이 그 글자를 내놓은 시점
        self.char_shown: list = []  # 글자 지연(표시): 마지막 글자를 말한 시점부터 partial 이벤트가 나간 시점
        self.seen_text = ""
        self.lags: list = []  # 처리 지연: 실제 시간 - 오디오 시간 (계속 커지면 밀리는 중)
        self.dec_s = 0.0
        self.audio_s = 0.0
        self.voiced_gap = 0.0  # [debug] 소리는 있는데 텍스트가 없는 누적 시간(초)
        self.gap_start_ms = 0.0

    # ── 입력 ──
    def process(self, frame: np.ndarray):
        if self.t0 is None:
            self.t0 = time.perf_counter()
        self.recv += len(frame)
        if self.paused:
            return
        self.pend.append(np.asarray(frame, dtype=np.float32))
        self.pend_n += len(frame)
        if self.pend_n >= self.feed_n:
            self._drain(rest=False)

    def pause(self):
        """녹음 일시정지: 진행 중인 발화는 확정하고 입력은 버림"""
        self._drain(rest=True)
        self._finish(force=True)
        self.paused = True

    def resume(self):
        self.base_ms = self.recv / 16.0
        self.fed = 0
        self.paused = False

    def flush(self):
        self._drain(rest=True)
        self.stream.input_finished()
        self._decode()
        self._finish(force=True)

    # ── 내부 ──
    def _drain(self, rest: bool):
        """쌓인 샘플을 feed_n 단위로 모델에 넣는다 (rest=True면 나머지도 전부)"""
        if not self.pend:
            return
        buf = np.concatenate(self.pend)
        n = len(buf) if rest else (len(buf) // self.feed_n) * self.feed_n
        self.pend = [buf[n:]] if n < len(buf) else []
        self.pend_n = len(buf) - n
        for off in range(0, n, self.feed_n):
            self._feed(buf[off : off + self.feed_n])

    def _cur_ms(self) -> float:
        return self.base_ms + self.fed / 16.0

    def _decode(self):
        t = time.perf_counter()
        while self.rec.is_ready(self.stream):
            self.rec.decode_stream(self.stream)
        self.dec_s += time.perf_counter() - t

    def _result(self):
        if hasattr(self.rec, "get_result_all"):
            return self.rec.get_result_all(self.stream)
        raw = self.rec.get_result(self.stream)  # 구버전: 문자열 또는 객체
        text = raw if isinstance(raw, str) else getattr(raw, "text", "")
        return SimpleNamespace(text=text, timestamps=[], ys_probs=[])

    def _feed(self, chunk: np.ndarray):
        self.stream.accept_waveform(SR, chunk)
        self.fed += len(chunk)
        self.audio_s += len(chunk) / SR
        self._decode()
        if self.t0 is not None and self.realtime:
            self.lags.append(time.perf_counter() - self.t0 - self.recv / SR)

        text = self._result().text.strip()
        if self.cfg.debug:
            self._debug_gap(chunk, bool(text))
        if text:
            self._partial(text)
        if self.rec.is_endpoint(self.stream):
            self._finish(force=False)

    def _debug_gap(self, chunk: np.ndarray, has_text: bool):
        """말소리 에너지는 큰데 모델이 텍스트를 내지 않는 구간을 찾아 알린다 (모델 누락 vs 코드 문제 구분용)"""
        voiced = float(np.sqrt(np.mean(chunk**2))) > 0.02
        if has_text or not voiced:
            if self.voiced_gap >= 1.0:
                print(
                    f"[누락 의심] {self.gap_start_ms / 1000:.1f}s 부근에서 소리 {self.voiced_gap:.1f}초가 "
                    f"텍스트 없이 지나감",
                    file=sys.stderr,
                )
            self.voiced_gap = 0.0
            return
        if self.voiced_gap == 0.0:
            self.gap_start_ms = self._cur_ms()
        self.voiced_gap += len(chunk) / SR

    def _abs_ms(self, ts_sec: float) -> float:
        """토큰 타임스탬프 → 회의 시간(ms). 구간 기준/전체 기준 어느 쪽이든 현재 시각 이내로 보정"""
        rel = self.base_ms + ts_sec * 1000.0
        return rel if rel <= self._cur_ms() + 100 else ts_sec * 1000.0

    def _partial(self, text: str):
        r = self._result()
        if not self.in_utt:
            self.utt_id += 1
            self.in_utt = True
            ts = list(getattr(r, "timestamps", []) or [])
            self.utt_start = max(
                0.0, self._abs_ms(ts[0]) if ts else self._cur_ms() - 300
            )
            self.last_text, self.last_emit = "", 0.0
        now = time.perf_counter()
        lag = self._char_lag(r, now)
        if text != self.seen_text:  # 모델이 글자를 새로 내놓은 순간
            self.seen_text = text
            if lag is not None:
                self.char_model.append(lag)
        if (
            text != self.last_text
            and now - self.last_emit >= self.cfg.partial_interval_s
        ):
            self._emit("partial", self.utt_start, self._cur_ms(), text, None)
            self.last_text, self.last_emit = text, now
            if lag is not None:
                self.char_shown.append(lag)

    def _char_lag(self, r, now: float) -> Optional[float]:
        """가장 최근 글자를 말한 시점부터 지금까지 걸린 시간(초). 실시간 입력일 때만, 토큰 시각이 있을 때만."""
        if self.t0 is None or not self.realtime:
            return None
        ts = list(getattr(r, "timestamps", []) or [])
        if not ts:
            return None
        spoken = self.t0 + self._abs_ms(ts[-1]) / 1000.0
        return max(0.0, now - spoken)

    @staticmethod
    def _conf(r) -> Optional[float]:
        probs = list(getattr(r, "ys_probs", []) or [])
        if not probs:
            return None
        c = (
            math.exp(float(np.mean(probs)))
            if all(p <= 0 for p in probs)
            else float(np.mean(probs))
        )
        return max(0.0, min(1.0, c))

    def _finish(self, force: bool):
        r = self._result()
        text = r.text.strip()
        if text and self.in_utt:
            cur = self._cur_ms()
            long_utt = (cur - self.utt_start) >= self.cfg.max_utterance_s * 1000 - 500
            # 말 끝 ≈ 확정 시점 - 무음 길이 (강제 종료/flush는 현재 시각)
            end = (
                cur
                if (force or long_utt)
                else max(self.utt_start + 200, cur - self.cfg.min_silence_s * 1000)
            )
            conf = self._conf(r)
            self._emit(
                "final",
                self.utt_start,
                end,
                text,
                None if conf is None else round(conf, 2),
            )
            if self.t0 is not None and self.realtime:
                self.final_wait.append(
                    max(0.0, time.perf_counter() - (self.t0 + end / 1000.0))
                )
        if not force or text:
            self.rec.reset(self.stream)  # 다음 발화를 위해 스트림 초기화
            self.base_ms += self.fed / 16.0
            self.fed = 0
        self.in_utt = False
        self.last_text = ""
        self.seen_text = ""

    def _emit(self, typ, s_ms, e_ms, text, conf):
        self.on_event(
            {
                "type": typ,
                "utterance_id": self.utt_id,
                "start_ms": int(s_ms),
                "end_ms": int(e_ms),
                "text": text,
                "confidence": conf,
            }
        )

    def report(self) -> str:
        rtf = self.dec_s / self.audio_s if self.audio_s else float("nan")
        parts = []
        if self.final_wait:
            w = self.final_wait
            parts.append(
                f"초안 {len(w)}건 | 말 끝→초안 p50={percentile(w, 0.5):.2f}s "
                f"p95={percentile(w, 0.95):.2f}s max={max(w):.2f}s"
            )
        parts.append(f"디코딩 RTF={rtf:.2f}")
        if self.char_shown:
            m, v = self.char_model, self.char_shown
            parts.append(
                f"글자 지연(말한 뒤 화면까지) p50={percentile(v, 0.5):.2f}s p95={percentile(v, 0.95):.2f}s "
                f"[모델만 p50={percentile(m, 0.5):.2f}s] ({len(v)}회)"
            )
        if self.lags:
            lg = [
                max(0.0, v) for v in self.lags
            ]  # 0에 가까우면 실시간을 따라가는 중인 것
            parts.append(
                f"처리 밀림 p95={percentile(lg, 0.95):.2f}s max={max(lg):.2f}s"
            )
        if not self.realtime:
            parts.append("(실시간 속도가 아니라 지연은 생략)")
        return " | ".join(parts)
