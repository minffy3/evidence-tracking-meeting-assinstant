#!/usr/bin/env python3
"""cli.py - 실시간 한국어 STT 명령행 (sherpa 초안 + Whisper 확정, JSON Lines 출력)

실행 예 (stt/ 폴더에서)
  python cli.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --list-devices
  python cli.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko              # 마이크
  python cli.py --whisper-model ./models/small --sherpa-model ./models/sherpa-ko --wav sample.wav --realtime
  python cli.py ... --print final      # 정본(확정)만 출력

이벤트는 stdout, 사람이 읽는 로그와 리포트는 stderr 로 나갑니다.
"""
import argparse
import json
import sys
import threading
from datetime import datetime

from stt_core import (HybridPipeline, SherpaConfig, WhisperConfig, feed_audio, load_audio,
                      load_replacements, run_mic)


def stdin_commands(pipe: HybridPipeline, stop: threading.Event):
    for line in sys.stdin:
        cmd = line.strip().lower()
        if cmd == "p":
            if pipe.paused:
                pipe.resume(); print("[STT] 재개", file=sys.stderr)
            else:
                pipe.pause(); print("[STT] 일시정지", file=sys.stderr)
        elif cmd == "q":
            stop.set(); return


def add_args(ap: argparse.ArgumentParser):
    g = ap.add_argument_group("공통")
    g.add_argument("--meeting-id", default=datetime.now().strftime("MTG-%Y%m%d-001"))
    g.add_argument("--max-utterance", type=float, default=15.0,
                   help="이 초를 넘기면 강제로 끊음 (두 엔진 공통, 짧을수록 확정 지연 상한이 줄지만 문장이 잘릴 수 있음)")
    g.add_argument("--min-silence-ms", type=int, default=600, help="이만큼 조용하면 발화 종료 (두 엔진 공통)")
    g.add_argument("--feed-ms", type=int, default=32, help="sherpa에 한 번에 넣는 오디오 길이 ms (기본 32, 이전 100)")
    g.add_argument("--partial-ms", type=int, default=100, help="화면 갱신(partial) 최소 간격 ms (기본 100, 이전 300)")
    w = ap.add_argument_group("Whisper (확정용)")
    w.add_argument("--whisper-model", help="로컬 faster-whisper 모델 폴더")
    w.add_argument("--device", default="auto", help="auto | cuda | cpu")
    w.add_argument("--compute-type", default="int8", help="int8 | int8_float16 | float16 ...")
    w.add_argument("--beam", type=int, default=2, help="빔 크기 (1이 가장 빠름)")
    w.add_argument("--cpu-threads", type=int, default=0, help="CPU 스레드 (0=기본). sherpa 스레드와 합쳐 코어 수 이내 권장")
    w.add_argument("--no-word-conf", action="store_true", help="단어 확신도 계산 생략 (속도 우선, 신뢰도는 근사)")
    w.add_argument("--glossary-file", help="용어집 텍스트 파일 (예: 기관명, 약어, 프로젝트명)")
    w.add_argument("--replace-file", help="치환 사전 (한 줄에 `틀린표기 = 올바른표기`). 확정 문장에만 적용")
    w.add_argument("--allow-download", action="store_true", help="(비권장) 모델 자동 다운로드 허용")
    s = ap.add_argument_group("sherpa-onnx (화면용)")
    s.add_argument("--sherpa-model", help="sherpa-onnx 스트리밍 모델 폴더")
    s.add_argument("--sherpa-threads", type=int, default=4, help="추론 스레드 수")
    s.add_argument("--fp32", action="store_true", help="int8 대신 fp32 모델 사용")
    s.add_argument("--provider", default="cpu", help="cpu | cuda | coreml (해당 빌드일 때만)")
    s.add_argument("--method", default="greedy_search", help="greedy_search | modified_beam_search")
    s.add_argument("--sherpa-encoder", default="")
    s.add_argument("--sherpa-decoder", default="")
    s.add_argument("--sherpa-joiner", default="")
    s.add_argument("--sherpa-tokens", default="")
    s.add_argument("--debug", action="store_true", help="소리는 있는데 텍스트가 없는 구간(누락 의심)을 stderr에 표시")


def build_configs(a, ap: argparse.ArgumentParser):
    if not a.whisper_model:
        ap.error("--whisper-model 이 필요합니다")
    if not a.sherpa_model:
        ap.error("--sherpa-model 이 필요합니다")
    glossary = ""
    if a.glossary_file:
        with open(a.glossary_file, encoding="utf-8") as f:
            glossary = f.read().strip()
    wcfg = WhisperConfig(model_path=a.whisper_model, device=a.device, compute_type=a.compute_type, beam=a.beam,
                         min_silence_ms=a.min_silence_ms, max_utterance_s=a.max_utterance, glossary=glossary,
                         allow_download=a.allow_download, cpu_threads=a.cpu_threads, word_conf=not a.no_word_conf,
                         replacements=load_replacements(a.replace_file) if a.replace_file else ())
    scfg = SherpaConfig(model_dir=a.sherpa_model, use_int8=not a.fp32, num_threads=a.sherpa_threads,
                        provider=a.provider, decoding_method=a.method, min_silence_s=a.min_silence_ms / 1000.0,
                        max_utterance_s=a.max_utterance, partial_interval_s=a.partial_ms / 1000.0,
                        feed_samples=int(a.feed_ms * 16), encoder=a.sherpa_encoder, decoder=a.sherpa_decoder,
                        joiner=a.sherpa_joiner, tokens=a.sherpa_tokens, debug=a.debug)
    return wcfg, scfg


def main():
    ap = argparse.ArgumentParser(description="실시간 한국어 STT: sherpa 초안 + Whisper 확정 (JSON Lines 출력)")
    add_args(ap)
    ap.add_argument("--mic-index", type=int, default=None, help="입력 장치 번호")
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--wav", help="마이크 대신 오디오 파일로 테스트")
    ap.add_argument("--realtime", action="store_true", help="--wav를 실제 속도로 재생 (지연 측정용)")
    ap.add_argument("--print", dest="print_mode", choices=["all", "no-partial", "final"], default="all",
                    help="all: 모든 이벤트 | no-partial: partial 제외 | final: Whisper 확정만 (정본)")
    ap.add_argument("--out", help="JSONL 파일로도 저장 (partial 제외)")
    a = ap.parse_args()

    if a.list_devices:
        import sounddevice as sd
        print(sd.query_devices()); return
    wcfg, scfg = build_configs(a, ap)
    out_f = open(a.out, "a", encoding="utf-8") if a.out else None

    def on_event(ev: dict):
        line = json.dumps(ev, ensure_ascii=False)
        t = ev["type"]
        if a.print_mode == "all" or (a.print_mode == "no-partial" and t != "partial") or t == "final":
            print(line, flush=True)
        if out_f and t != "partial":
            out_f.write(line + "\n"); out_f.flush()

    print("[STT] 모델 로딩...", file=sys.stderr)
    pipe = HybridPipeline(a.meeting_id, wcfg, scfg, on_event, realtime=(a.realtime or not a.wav))
    stop = threading.Event()
    try:
        if a.wav:
            feed_audio(pipe, load_audio(a.wav), a.realtime, stop)
        else:
            threading.Thread(target=stdin_commands, args=(pipe, stop), daemon=True).start()
            run_mic(pipe, a.mic_index, stop)
    except KeyboardInterrupt:
        pass
    finally:
        pipe.flush()
        pipe.close()
        print("\n" + pipe.report(), file=sys.stderr)


if __name__ == "__main__":
    main()
