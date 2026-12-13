"""Silero VAD 래퍼 (발화의 시작/끝을 알려 준다)"""

import numpy as np

from .config import SR, WhisperConfig


class SileroVAD:
    def __init__(self, cfg: WhisperConfig):
        import torch
        from silero_vad import load_silero_vad, VADIterator

        torch.set_num_threads(1)
        self._torch = torch
        self.it = VADIterator(
            load_silero_vad(),
            threshold=cfg.vad_threshold,
            sampling_rate=SR,
            min_silence_duration_ms=cfg.min_silence_ms,
            speech_pad_ms=cfg.speech_pad_ms,
        )

    def reset(self):
        self.it.reset_states()

    def __call__(self, frame: np.ndarray):
        # 반환: {'start': sample} / {'end': sample} / None  (샘플 인덱스는 reset 이후 기준)
        return self.it(self._torch.from_numpy(frame))
