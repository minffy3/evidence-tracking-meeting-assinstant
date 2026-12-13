"""오디오 입력: 파일 읽기(테스트), 파일을 프레임으로 공급, 마이크 입력을 담당한다."""

from __future__ import annotations

import queue
import shutil
import subprocess
import sys
import threading
import time
import wave
from typing import TYPE_CHECKING, Optional

import numpy as np

from .config import FRAME, SR

if TYPE_CHECKING:
    from .pipeline import HybridPipeline


def load_audio(path: str) -> np.ndarray:
    """어떤 형식이든 16kHz mono float32로. ffmpeg를 wav로 직접 읽기 시도 후 faster-whisper 디코더 순서로 시도한다."""
    if shutil.which("ffmpeg"):
        out = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                path,
                "-f",
                "f32le",
                "-ac",
                "1",
                "-ar",
                str(SR),
                "-",
            ],
            capture_output=True,
        )
        if out.returncode == 0 and out.stdout:
            return np.frombuffer(out.stdout, dtype=np.float32).copy()
    try:
        with wave.open(path, "rb") as w:
            ch, width, sr, n = (
                w.getnchannels(),
                w.getsampwidth(),
                w.getframerate(),
                w.getnframes(),
            )
            raw = w.readframes(n)
        if width != 2:
            raise ValueError("16bit PCM wav만 직접 읽을 수 있습니다")
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            x = x.reshape(-1, ch).mean(axis=1)
        if sr != SR:
            t = np.arange(int(len(x) * SR / sr)) * (sr / SR)
            x = np.interp(t, np.arange(len(x)), x).astype(np.float32)
        return x
    except Exception:
        pass
    try:
        from faster_whisper import decode_audio

        return decode_audio(path, sampling_rate=SR).astype(np.float32)
    except Exception as e:
        raise SystemExit(
            f"[오류] 오디오를 읽지 못했습니다: {e}\n"
            f"  → 'brew install ffmpeg' 후 다시 시도하거나, 16kHz mono wav로 변환하세요."
        )


def feed_audio(
    pipe: "HybridPipeline", pcm: np.ndarray, realtime: bool, stop: threading.Event
) -> bool:
    """오디오 배열을 512샘플씩 파이프라인에 넣는다. 끝까지 넣었으면 True, 중간에 stop이면 False"""
    pcm = np.concatenate(
        [pcm, np.zeros(int(SR * 2.0), np.float32)]
    )  # 마지막 발화 종료 유도
    t0 = time.perf_counter()
    for off in range(0, len(pcm) - FRAME + 1, FRAME):
        if stop.is_set():
            return False
        if realtime:
            wait = t0 + off / SR - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
        pipe.process(pcm[off : off + FRAME])
    return True


def run_mic(
    pipe: "HybridPipeline",
    device_index: Optional[int],
    stop: threading.Event,
    hint: bool = True,
):
    import sounddevice as sd

    q: queue.Queue = queue.Queue(maxsize=2000)
    dropped = [0]

    def cb(indata, frames, t, status):  # 콜백에서는 큐에 넣기만 한다
        try:
            q.put_nowait(indata[:, 0].copy())
        except queue.Full:
            dropped[0] += 1

    try:
        try:
            stream = sd.InputStream(
                samplerate=SR,
                channels=1,
                dtype="float32",
                blocksize=FRAME,
                device=device_index,
                callback=cb,
                latency="low",
            )
        except Exception:  # 장치가 low 지연을 지원하지 않으면 기본값으로
            stream = sd.InputStream(
                samplerate=SR,
                channels=1,
                dtype="float32",
                blocksize=FRAME,
                device=device_index,
                callback=cb,
            )
    except Exception as e:
        raise SystemExit(
            f"[오류] 16kHz 마이크 열기 실패: {e}\n"
            f"  --list-devices 로 다른 장치를 고르거나, 소리 설정에서 샘플레이트를 확인하세요."
        )
    with stream:
        if hint:
            print(
                "[STT] 듣는 중... (p+Enter: 일시정지/재개, q+Enter: 종료)",
                file=sys.stderr,
            )
        while not stop.is_set():
            try:
                pipe.process(q.get(timeout=0.2))
            except queue.Empty:
                continue
    if dropped[0]:
        print(f"[경고] 입력 프레임 {dropped[0]}개 유실 (처리 지연)", file=sys.stderr)
