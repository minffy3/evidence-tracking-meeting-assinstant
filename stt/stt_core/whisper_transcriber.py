"""faster-whisper로 발화 하나를 전사한다 (모델 호출 + 무음/환각 필터 + 치환)"""

import inspect
import math
import sys

import numpy as np

from .config import SR, WhisperConfig
from .text_guard import TextGuard


class WhisperTranscriber:
    def __init__(self, cfg: WhisperConfig):
        from faster_whisper import WhisperModel

        self.cfg = cfg
        self.model = WhisperModel(
            cfg.model_path,
            device=cfg.device,
            compute_type=cfg.compute_type,
            local_files_only=not cfg.allow_download,
            cpu_threads=cfg.cpu_threads,
        )
        self.guard = TextGuard(cfg.glossary, cfg.replacements)
        # 반복 루프가 길게 이어져 다음 문장들을 밀어내지 않도록 생성 토큰 수에 상한을 둔다 (지원하는 버전에서만)
        self._cap_tokens = (
            "max_new_tokens" in inspect.signature(self.model.transcribe).parameters
        )
        self.dropped: dict = {}  # 사유별로 버린 횟수 (리포트용)

    def __call__(self, audio: np.ndarray):
        """returns (text, confidence|None, discard: bool)"""
        c = self.cfg
        extra = {}
        if self._cap_tokens:
            extra["max_new_tokens"] = int(min(224, 24 + 16 * len(audio) / SR))
        segs, _ = self.model.transcribe(
            audio,
            language="ko",
            beam_size=c.beam,
            temperature=0.0,
            condition_on_previous_text=False,  # 이전 문장에 끌려 반복되는 현상 방지
            word_timestamps=c.word_conf,
            initial_prompt=c.glossary or None,
            vad_filter=False,  # VAD는 직접 처리
            **extra,
        )
        segs = list(segs)
        if not segs:
            return "", None, True
        text = " ".join(s.text.strip() for s in segs).strip()

        # 무음/환각 필터
        if all(
            s.no_speech_prob > c.no_speech_thr and s.avg_logprob < c.logprob_thr
            for s in segs
        ):
            return text, None, True
        why = self.guard.is_junk(text)
        if why:
            self.dropped[why] = self.dropped.get(why, 0) + 1
            print(f"[버림:{why}] {text[:50]}", file=sys.stderr)
            return text, None, True
        text = self.guard.fix(text)

        probs = (
            [w.probability for s in segs for w in (s.words or [])]
            if c.word_conf
            else []
        )
        if probs:
            conf = float(np.mean(probs))
        else:
            conf = float(math.exp(np.mean([s.avg_logprob for s in segs])))
        return text, conf, False
