"""모델 없이 STT 원본 이벤트 형식을 재생함. 음성을 인식하지 않음."""

import argparse
import json
import sys
import threading
import time


def main():
    # 소스별 ID 충돌·초안 교체·미확정 표시를 확인할 이벤트를 재생함.
    parser = argparse.ArgumentParser()
    parser.add_argument("--meeting-id", required=True)
    args = parser.parse_args()
    paused, stopped = threading.Event(), threading.Event()

    def commands():
        # 재생 프로세스에서 일시정지·재개·종료 명령을 수신함.
        for line in sys.stdin:
            if line.strip() == "q":
                stopped.set()
                return
            if line.strip() == "p":
                paused.clear() if paused.is_set() else paused.set()

    threading.Thread(target=commands, daemon=True).start()
    events = [
        ("partial", "sherpa", 1, 0, 1800, "배포는 11월", {}),
        ("draft", "sherpa", 1, 0, 2200, "배포는 11월 30일로 바꾸죠.", {}),
        ("final", "whisper", 1, 0, 2300, "배포는 11월 30일로 변경하겠습니다.", {"supersedes": [1]}),
        ("partial", "sherpa", 1, 0, 2300, "늦게 도착한 중복 초안", {}),
        ("draft", "sherpa", 2, 2600, 3400, "저는 그날 안 됩니다.", {}),
        ("final", "whisper", 2, 2600, 3500, "저는 그날 참석할 수 없습니다.", {"supersedes": [2]}),
        ("draft", "sherpa", 3, 3800, 4400, "그런데", {}),
        ("unconfirmed", "sherpa", 3, 3800, 4400, "그런데", {}),
        ("final", "whisper", 3, 4700, 6000, "일정 확정은 보류하겠습니다.", {"supersedes": []}),
    ]
    for kind, source, uid, start, end, text, extra in events:
        for _ in range(5):
            while paused.is_set() and not stopped.is_set():
                stopped.wait(0.02)
            if stopped.wait(0.04):
                return
        print(json.dumps({"type": kind, "source": source, "meeting_id": args.meeting_id,
                          "utterance_id": uid, "start_ms": start, "end_ms": end,
                          "speaker": None, "text": text, "confidence": None,
                          **extra}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
