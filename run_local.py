"""로컬 통합 실행기임. 기본값은 모델 없이 원본 이벤트 형식을 검증하는 재생 모드임."""

import argparse
import json
import logging
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def main():
    # 로컬 모델·입력 설정을 받아 UI 측 통합 백엔드를 실행함.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["replay", "live", "demo", "qa"], default="replay")
    parser.add_argument("--whisper-model")
    parser.add_argument("--sherpa-model")
    parser.add_argument("--embedding-model")
    parser.add_argument("--judge", choices=["team", "rules"], default="team")
    parser.add_argument("--audio", help="생략하면 실제 모드에서 마이크를 사용함.")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--mic-index", type=int)
    args = parser.parse_args()
    config = vars(args)
    if args.mode == "live":
        keys = ["whisper_model", "sherpa_model"]
        if args.judge == "team":
            keys.append("embedding_model")
        for key in keys:
            if not config[key]:
                parser.error(f"실제 실행에는 --{key.replace('_', '-')} 경로가 필요합니다.")
    for key in ("whisper_model", "sherpa_model", "embedding_model", "audio"):
        if config[key]:
            config[key] = str(Path(config[key]).expanduser().resolve())
    os.environ["MEETING_LOCAL_CONFIG"] = json.dumps(config)
    os.environ["ANONYMIZED_TELEMETRY"] = "False"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.path.insert(0, str(ROOT / "MeetingAssistant_v0_4_0"))
    from app import main as ui_main
    sys.argv = [str(ROOT / "MeetingAssistant_v0_4_0" / "app.py")]
    if args.mode != "demo":
        sys.argv += ["--backend", "local_integration.backend:create_backend"]
    ui_main()


if __name__ == "__main__":
    main()
