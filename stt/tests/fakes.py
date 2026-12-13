"""모델 없이 파이프라인을 돌리기 위한 가짜 부품들 (sherpa 인식기, Whisper 전사기, VAD)"""

import time
import types

import numpy as np


def collect():
    ev = []
    return ev, ev.append


def sh(typ, uid, s, e, text="초안"):
    """sherpa 엔진이 내보내는 이벤트 모양"""
    return {
        "type": typ,
        "utterance_id": uid,
        "start_ms": s,
        "end_ms": e,
        "text": text,
        "confidence": 0.5,
    }


def wh(uid, s, e, text="확정"):
    """Whisper 엔진이 내보내는 이벤트 모양"""
    return {
        "type": "final",
        "utterance_id": uid,
        "start_ms": s,
        "end_ms": e,
        "text": text,
        "confidence": 0.9,
    }


def types_of(ev):
    return [(e["type"], e["source"], e["utterance_id"]) for e in ev]


class Stream:
    def __init__(self):
        self.chunks, self.sizes = [], []

    def accept_waveform(self, sr, x):
        self.chunks.append(np.asarray(x))
        self.sizes.append(len(x))

    def input_finished(self):
        pass


class FakeRec:
    """에너지가 있는 구간을 단어로 바꾸는 가짜 스트리밍 인식기"""

    def __init__(self, cfg):
        self.cfg = cfg
        self.sizes = []

    def create_stream(self):
        return Stream()

    def is_ready(self, st):
        return False

    def decode_stream(self, st):
        pass

    def get_result_all(self, st):
        x = np.concatenate(st.chunks) if st.chunks else np.zeros(0)
        n = int((np.abs(x) > 0.05).sum() / 16000 / 0.5)
        return types.SimpleNamespace(
            text=" ".join(f"단어{i}" for i in range(n)),
            timestamps=[0.3] * n,
            ys_probs=[-0.1] * n,
        )

    def is_endpoint(self, st):
        x = np.concatenate(st.chunks) if st.chunks else np.zeros(0)
        loud = np.nonzero(np.abs(x) > 0.05)[0]
        return bool(len(loud)) and (len(x) - loud[-1]) / 16000 >= self.cfg.min_silence_s

    def reset(self, st):
        self.sizes += st.sizes
        st.chunks, st.sizes = [], []


class FakeTranscriber:
    def __call__(self, audio):
        time.sleep(0.15)
        return f"위스퍼 {len(audio) / 16000:.1f}초", 0.9, False


class FakeVAD:
    def __init__(self):
        self.reset()

    def reset(self):
        self.n, self.sp, self.sil = 0, False, 0

    def __call__(self, f):
        i = self.n
        self.n += 512
        loud = np.abs(f).max() > 0.05
        if loud and not self.sp:
            self.sp, self.sil = True, 0
            return {"start": i}
        if self.sp:
            self.sil = 0 if loud else self.sil + 512
            if self.sil >= 9600:
                self.sp = False
                return {"end": i}
        return None
