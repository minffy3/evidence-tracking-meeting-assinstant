"""별도 프로세스에서 팀 임베딩·판단 모듈을 호출함. JSONL로 UI와 통신함."""

import argparse
from contextlib import redirect_stdout
from dataclasses import asdict
import json
from pathlib import Path
import sys


def emit(data):
    # UTF-8 JSON 한 줄을 부모 프로세스에 전달함.
    print(json.dumps(data, ensure_ascii=False), flush=True)


def main():
    # 팀 공개 API로 확정문을 처리하고 원래 결과 필드를 유지해 반환함.
    parser = argparse.ArgumentParser()
    parser.add_argument("--model")
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--rules", action="store_true")
    args = parser.parse_args()
    embedder = judge = None
    history = {}
    try:
        if not args.replay and not args.rules:
            root = Path(__file__).resolve().parents[2]
            sys.path.insert(0, str(root / "handoff"))
            with redirect_stdout(sys.stderr):
                from meeting_realtime import RealtimeEmbedder, RealtimeJudge, TranscriptChunk
                embedder = RealtimeEmbedder(model_path=args.model)
                judge = RealtimeJudge(model_path=args.model, include_type=True)
        emit({"type": "ready"})
        for line in sys.stdin:
            request = json.loads(line)
            if request.get("type") == "stop":
                break
            transcript = request["transcript"]
            if args.replay:
                # 미리 작성한 검증 결과를 재생함. 실제 모델 판단으로 표현하지 않음.
                judged = {"text": transcript["text"], "should_analyze": True,
                          "decision": "ANALYZE", "max_probability": 0.9,
                          "condition_probs": {"change_plan": 0.9},
                          "triggered_conditions": ["change_plan"],
                          "used_context": "c0", "context_reason": "fixture_replay",
                          "latency_ms": 0, "utterance_type": "CHANGE",
                          "utterance_type_probs": {"CHANGE": 0.9},
                          "chunk_id": transcript["id"], "timestamp": None,
                          "speaker": transcript.get("speaker")}
                embedded = {"text": transcript["text"], "vector": [1.0, 0.0],
                            "dim": 2, "latency_ms": 0, "chunk_id": transcript["id"],
                            "timestamp": None, "speaker": transcript.get("speaker")}
            elif args.rules:
                from rule_judge import judge_text
                judged = judge_text(transcript)
                embedded = {"text": transcript["text"], "vector": [], "dim": 0,
                            "chunk_id": transcript["id"], "mode": "rules_no_embedding"}
            else:
                item = TranscriptChunk(text=transcript["text"], chunk_id=transcript["id"],
                                       timestamp=str(transcript["start_seconds"]),
                                       speaker=transcript.get("speaker") or None)
                with redirect_stdout(sys.stderr):
                    # 동일 정본 수정이 문맥에 중복 누적되지 않도록 원본 ID별로 보관함.
                    preceding = [entry["text"] for entry in sorted(history.values(), key=lambda e: e["start_seconds"])
                                 if entry["id"] != transcript["id"]
                                 and entry["start_seconds"] <= transcript["start_seconds"]][-3:]
                    judged = asdict(judge.judge(item, prev_texts=preceding))
                    embedded = asdict(embedder.embed(item))
            history[transcript["id"]] = transcript
            emit({"type": "analysis", "session_id": request["session_id"],
                  "transcript": transcript, "judge": judged, "embedding": embedded,
                  "replay": args.replay})
    except Exception as error:
        emit({"type": "error", "message": str(error)})
        return 1
    finally:
        with redirect_stdout(sys.stderr):
            if judge is not None:
                judge.close()
            if embedder is not None:
                embedder.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
