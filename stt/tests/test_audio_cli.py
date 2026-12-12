"""오디오 읽기/공급과 CLI 설정 변환을 점검한다 (모델 불필요)"""

import argparse
import contextlib
import io
import os
import tempfile
import threading
import unittest
import wave

import numpy as np

import cli
from stt_core import FRAME, SR, feed_audio, load_audio


class FakePipe:
    def __init__(self):
        self.frames = []

    def process(self, frame):
        self.frames.append(frame)


class FeedAudioTest(unittest.TestCase):
    def test_frame_count_and_size(self):
        pipe = FakePipe()
        ok = feed_audio(
            pipe, np.zeros(SR, np.float32), False, threading.Event()
        )  # 1초 + 뒤 2초 무음
        self.assertTrue(ok)
        self.assertEqual(len(pipe.frames), 93)  # (48000 - 512) 까지 512 간격 -> 93개
        self.assertTrue(all(len(f) == FRAME for f in pipe.frames))

    def test_stop(self):
        pipe = FakePipe()
        stop = threading.Event()
        stop.set()
        self.assertFalse(feed_audio(pipe, np.zeros(SR, np.float32), False, stop))
        self.assertEqual(pipe.frames, [])


class LoadAudioTest(unittest.TestCase):
    def test_wav_roundtrip(self):
        t = np.arange(SR) / SR
        x = 0.5 * np.sin(2 * np.pi * 440 * t)
        pcm = (x * 32767).astype(np.int16)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tone.wav")
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes(pcm.tobytes())
            y = load_audio(path)
        self.assertEqual(y.dtype, np.float32)
        self.assertEqual(len(y), SR)
        self.assertAlmostEqual(float(np.max(np.abs(y))), 0.5, places=2)
        self.assertAlmostEqual(float(np.sqrt(np.mean(y**2))), 0.354, places=2)


class CliConfigTest(unittest.TestCase):
    def parse(self, *extra):
        ap = argparse.ArgumentParser()
        cli.add_args(ap)
        return ap, ap.parse_args(
            ["--whisper-model", "w", "--sherpa-model", "s", *extra]
        )

    def test_defaults(self):
        ap, a = self.parse()
        wcfg, scfg = cli.build_configs(a, ap)
        self.assertEqual(
            (wcfg.model_path, wcfg.min_silence_ms, wcfg.beam), ("w", 600, 2)
        )
        self.assertEqual(
            (scfg.model_dir, scfg.min_silence_s, scfg.feed_samples), ("s", 0.6, 512)
        )
        self.assertFalse(
            wcfg.allow_download
        )  # 폐쇄망 환경이기 때문에 기본은 다운로드 금지

    def test_overrides(self):
        ap, a = self.parse(
            "--min-silence-ms", "800", "--feed-ms", "100", "--no-word-conf", "--debug"
        )
        wcfg, scfg = cli.build_configs(a, ap)
        self.assertEqual((wcfg.min_silence_ms, scfg.min_silence_s), (800, 0.8))
        self.assertEqual(scfg.feed_samples, 1600)
        self.assertFalse(wcfg.word_conf)
        self.assertTrue(scfg.debug)

    def test_model_required(self):
        ap = argparse.ArgumentParser()
        cli.add_args(ap)
        a = ap.parse_args([])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.build_configs(a, ap)


if __name__ == "__main__":
    unittest.main()
