"""가짜 엔진으로 두 엔진 + 병합기 전체 흐름을 점검한다 (모델 불필요)"""

import threading
import time
import types
import unittest

import numpy as np

from fakes import FakeRec, FakeTranscriber, FakeVAD, collect, types_of
from stt_core import (
    FEED_SAMPLES,
    FRAME,
    HybridPipeline,
    SherpaConfig,
    WhisperConfig,
    feed_audio,
)
from stt_core.sherpa_engine import SherpaEngine


class PipelineTest(unittest.TestCase):
    def test_full_flow(self):
        sr = 16000
        rng = np.random.default_rng(0)
        x = np.zeros(sr * 14, np.float32)
        for a, b in [(0.5, 3.0), (4.6, 7.6), (9.0, 10.5)]:
            x[int(a * sr) : int(b * sr)] = rng.uniform(-0.3, 0.3, int((b - a) * sr))
        ev, cb = collect()
        scfg = SherpaConfig(model_dir="x")
        rec = FakeRec(scfg)
        pipe = HybridPipeline(
            "MTG",
            WhisperConfig(model_path="x"),
            scfg,
            cb,
            transcriber=FakeTranscriber(),
            vad=FakeVAD(),
            recognizer=rec,
            realtime=False,
        )
        self.assertTrue(feed_audio(pipe, x, False, threading.Event()))
        pipe.flush()
        pipe.close()

        finals = [e for e in ev if e["type"] == "final"]
        self.assertEqual(len(finals), 3, types_of(ev))
        self.assertTrue(all(e["source"] == "whisper" for e in finals))
        self.assertEqual(len([e for e in ev if e["type"] == "draft"]), 3, types_of(ev))
        replaced = sorted(i for f in finals for i in f["supersedes"]) + [
            e["utterance_id"] for e in ev if e["type"] == "drop"
        ]
        self.assertEqual(
            sorted(replaced), [1, 2, 3], types_of(ev)
        )  # 초안 3개가 모두 확정으로 교체
        self.assertFalse([e for e in ev if e["type"] == "unconfirmed"])
        self.assertTrue(any(e["type"] == "partial" for e in ev))
        # sherpa 입력은 항상 정확히 feed_samples 단위 (마지막 잔여분 제외)
        sizes = rec.sizes
        self.assertTrue(
            sizes and sizes.count(FEED_SAMPLES) >= len(sizes) - 2, set(sizes)
        )
        # 확정 순서 보장 + 필수 필드
        self.assertEqual([f["utterance_id"] for f in finals], [1, 2, 3])
        need = {
            "type",
            "source",
            "meeting_id",
            "utterance_id",
            "speaker",
            "start_ms",
            "end_ms",
            "text",
            "confidence",
        }
        for e in ev:
            self.assertTrue(need <= set(e), e)
        rep = pipe.report()
        self.assertEqual(rep.count("지연은 생략"), 2, rep)
        self.assertNotIn("p50=-", rep)  # 빠른 입력에서는 음수 지연이 나오면 안 됨

    def test_pause_resume(self):
        sr = 16000
        ev, cb = collect()
        scfg = SherpaConfig(model_dir="x")
        pipe = HybridPipeline(
            "M",
            WhisperConfig(model_path="x"),
            scfg,
            cb,
            transcriber=FakeTranscriber(),
            vad=FakeVAD(),
            recognizer=FakeRec(scfg),
        )
        rng = np.random.default_rng(1)
        loud = rng.uniform(-0.3, 0.3, sr * 2).astype(np.float32)
        feed_audio(
            pipe,
            np.concatenate([np.zeros(sr, np.float32), loud]),
            False,
            threading.Event(),
        )
        pipe.pause()
        for _ in range(40):  # 일시정지 중 입력은 무시
            pipe.process(rng.uniform(-0.3, 0.3, FRAME).astype(np.float32))
        pipe.resume()
        pipe.flush()
        pipe.close()
        self.assertEqual(len([e for e in ev if e["type"] == "final"]), 1, types_of(ev))


class SherpaEngineTest(unittest.TestCase):
    def test_char_lag_and_feed_size(self):
        ev, cb = collect()
        scfg = SherpaConfig(model_dir="x", feed_samples=1600, partial_interval_s=0.05)
        eng = SherpaEngine(scfg, cb, recognizer=FakeRec(scfg), realtime=True)
        self.assertEqual(eng.feed_n, 1600)
        eng.t0 = time.perf_counter() - 2.0  # 입력 시작이 2초 전
        r = types.SimpleNamespace(text="가", timestamps=[1.5], ys_probs=[-0.1])
        lag = eng._char_lag(r, time.perf_counter())
        self.assertTrue(
            0.4 < lag < 0.6, lag
        )  # 1.5초에 말한 글자가 2.0초에 표시 -> 약 0.5초
        no_ts = types.SimpleNamespace(text="가", timestamps=[], ys_probs=[])
        self.assertIsNone(eng._char_lag(no_ts, time.perf_counter()))
        eng.realtime = False
        self.assertIsNone(eng._char_lag(r, time.perf_counter()))
        # 보고서에 글자 지연이 나온다
        eng.realtime = True
        eng.char_shown, eng.char_model = [0.4, 0.5, 0.6], [0.3, 0.4, 0.5]
        self.assertIn("글자 지연", eng.report())

    def test_defaults(self):
        c = SherpaConfig(model_dir="x")
        self.assertEqual(
            (c.feed_samples, c.partial_interval_s), (512, 0.1)
        )  # 기본은 32ms 공급, 100ms 갱신


if __name__ == "__main__":
    unittest.main()
