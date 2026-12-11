#!/usr/bin/env python3
"""web_demo.py - sherpa 초안 + Whisper 확정 테스트 웹 데모 (표준 라이브러리 서버)

stt/ 폴더에서 실행한다.

  # 녹음 파일 재생
  python web_demo.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --device cpu --audio data/sample.wav
  # 마이크 입력
  python web_demo.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --device cpu --mic

  → 브라우저에서 http://127.0.0.1:8000 열기 → [시작]

화면: 말하는 동안 sherpa 글자가 회색(초안)으로 뜨고, 같은 구간의 Whisper 확정 문장이 도착하면
      파란 문장으로 바뀐다. Whisper가 확정하지 않은 초안은 "Whisper 미확인"으로 남는다.
      보기 모드: 통합(기본) / 확정만(Whisper) / 초안만(sherpa 원본)
/log 주소에서 지금까지의 이벤트(partial 제외)를 JSON Lines 로 다운받을 수 있다.
"""

import argparse
import json
import mimetypes
import os
import queue
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cli import add_args, build_configs
from stt_core import HybridPipeline, feed_audio, load_audio, run_mic
from stt_core.sherpa_model import build_recognizer
from stt_core.vad import SileroVAD
from stt_core.whisper_transcriber import WhisperTranscriber

HTML_PATH = Path(__file__).with_name("web") / "index.html"


def load_html() -> str:
    return HTML_PATH.read_text(encoding="utf-8")


class App:
    def __init__(self, a, wcfg, scfg):
        self.a, self.wcfg, self.scfg = a, wcfg, scfg
        self.mic = a.audio is None
        self.audio_path = a.audio
        # 모델은 한 번만 로딩해서 실행마다 재사용
        self.transcriber = WhisperTranscriber(wcfg)
        self.vad = SileroVAD(wcfg)
        self.recognizer = build_recognizer(scfg)
        self.pcm = None if self.mic else load_audio(a.audio)

        self.subs, self.log = [], []
        self.lock = threading.Lock()
        self.running = False
        self.run_id = 0
        self.stop_ev = threading.Event()

    def cfg_text(self) -> str:
        s, w = self.scfg, self.wcfg
        name = lambda p: os.path.basename(os.path.normpath(p))
        return (
            f"화면용 sherpa-onnx · 모델 {name(s.model_dir)} · {'int8' if s.use_int8 else 'fp32'} · "
            f"{s.decoding_method} · 스레드 {s.num_threads} · {s.provider}\n"
            f"확정용 whisper · 모델 {name(w.model_path)} · beam {w.beam} · {w.device}/{w.compute_type} · "
            f"스레드 {w.cpu_threads or '기본'} · 단어확신도 {'켬' if w.word_conf else '끔'} · "
            f"용어집 {'있음' if w.glossary else '없음'} · 치환 {len(w.replacements)}건   "
            f"┃ 공통: 최대발화 {w.max_utterance_s:g}s · 무음 {w.min_silence_ms}ms"
        )

    def broadcast(self, ev):
        if ev["type"] != "partial":
            self.log.append(ev)
            if ev["type"] == "done":
                print("[결과]\n" + ev["report"], flush=True)
            else:
                print(
                    f"[이벤트] {ev['source']:7s} {ev['type']:11s} #{ev['utterance_id']:<3} {ev['text']}",
                    flush=True,
                )
        elif self.a.verbose:
            print(
                f"[이벤트] {ev['source']:7s} partial     #{ev['utterance_id']:<3} {ev['text']}",
                flush=True,
            )
        with self.lock:
            for q in self.subs:
                q.put(ev)

    def start(self) -> bool:
        with self.lock:
            if self.running:
                return False
            self.running = True
            self.run_id += 1
            rid = self.run_id
        self.stop_ev.clear()
        print("[데모] 시작 요청 받음", flush=True)
        threading.Thread(target=self._run, args=(rid,), daemon=True).start()
        return True

    def stop(self):
        if not self.mic:
            self.run_id += (
                1  # 파일 모드: 정지 = 초기화. 이후 늦게 도착하는 이벤트는 버린다
            )
        self.stop_ev.set()

    def _run(self, rid: int):
        pipe = None
        try:
            self.log.clear()

            def sink(ev):
                if rid == self.run_id:
                    self.broadcast(ev)

            pipe = HybridPipeline(
                self.a.meeting_id,
                self.wcfg,
                self.scfg,
                sink,
                transcriber=self.transcriber,
                vad=self.vad,
                recognizer=self.recognizer,
                realtime=True,
            )
            if self.mic:
                run_mic(pipe, self.a.mic_index, self.stop_ev, hint=False)
                finished = True  # 마이크: 정지 = 정상 종료 (남은 발화 확정)
            else:
                finished = feed_audio(pipe, self.pcm, True, self.stop_ev)
            if finished and rid == self.run_id:
                pipe.flush()
                if rid == self.run_id:
                    self.broadcast({"type": "done", "report": pipe.report()})
        except SystemExit as e:
            print(e, file=sys.stderr)
            self.broadcast({"type": "done", "report": f"오류: {e}"})
        except Exception:
            traceback.print_exc()
            self.broadcast(
                {
                    "type": "done",
                    "report": "서버 오류 - 터미널의 에러 메시지를 확인하세요",
                }
            )
        finally:
            if pipe:
                pipe.close()  # 진행 중이던 전사가 끝날 때까지 기다린 뒤 해제
            self.running = False


def make_handler(app: App):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                audio = (
                    ""
                    if app.mic
                    else '<audio id="audio" src="/audio" controls preload="auto"></audio>'
                )
                page = (
                    load_html()
                    .replace("__CFG__", app.cfg_text())
                    .replace("__AUDIO__", audio)
                    .replace("__MIC__", "true" if app.mic else "false")
                    .replace(
                        "__STOPLABEL__",
                        "종료 (남은 발화 확정)" if app.mic else "정지/초기화",
                    )
                )
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            elif self.path == "/audio" and not app.mic:
                self._audio()
            elif self.path == "/events":
                self._events()
            elif self.path == "/favicon.ico":
                self._send(204)
            elif self.path == "/log":
                body = "\n".join(
                    json.dumps(e, ensure_ascii=False)
                    for e in list(app.log)
                    if e["type"] != "done"
                )
                self._send(
                    200,
                    (body + "\n").encode("utf-8"),
                    "application/x-ndjson; charset=utf-8",
                )
            else:
                self._send(404, b"not found")

        def do_POST(self):
            if self.path == "/start":
                self._send(200 if app.start() else 409, b"ok")
            elif self.path == "/stop":
                app.stop()
                self._send(200, b"ok")
            else:
                self._send(404, b"not found")

        def _audio(self):  # Safari 등을 위해 Range 요청 지원
            path = app.audio_path
            size = os.path.getsize(path)
            ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
            start, end, code = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                s, _, e = rng[6:].partition("-")
                start = int(s) if s else 0
                end = min(int(e) if e else size - 1, size - 1)
                code = 206
            with open(path, "rb") as f:
                f.seek(start)
                body = f.read(end - start + 1)
            extra = {"Accept-Ranges": "bytes"}
            if code == 206:
                extra["Content-Range"] = f"bytes {start}-{end}/{size}"
            self._send(code, body, ctype, extra)

        def _events(self):
            q = queue.Queue()
            with app.lock:
                app.subs.append(q)
            print(f"[데모] 화면 연결됨 (현재 {len(app.subs)}개)", flush=True)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    try:
                        ev = q.get(timeout=15)
                        self.wfile.write(
                            f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode(
                                "utf-8"
                            )
                        )
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass  # 브라우저 탭을 닫거나 새로고침하면 정상적으로 발생
            finally:
                with app.lock:
                    if q in app.subs:
                        app.subs.remove(q)

    return H


def main():
    ap = argparse.ArgumentParser(description="sherpa 초안 + Whisper 확정 웹 데모")
    add_args(ap)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--audio", help="녹음 파일 (실시간 입력처럼 재생)")
    src.add_argument("--mic", action="store_true", help="마이크 입력")
    ap.add_argument("--mic-index", type=int, default=None, help="입력 장치 번호")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument(
        "--verbose", action="store_true", help="터미널에 partial 이벤트도 출력"
    )
    a = ap.parse_args()
    wcfg, scfg = build_configs(a, ap)

    print("[데모] 모델 로딩 중...")
    app = App(a, wcfg, scfg)
    print("[데모] 설정:\n" + app.cfg_text())
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(app))
    srv.daemon_threads = True
    print(
        f"[데모] 준비 완료 → 브라우저에서 http://127.0.0.1:{a.port} 를 여세요 (Ctrl+C 종료)"
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
