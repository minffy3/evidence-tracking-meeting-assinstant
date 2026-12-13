"""인터넷 연결 준비 PC에서만 실행한다."""
from pathlib import Path
import sys
from huggingface_hub import snapshot_download
from handoff.download_model import main as download_judge

ROOT = Path(__file__).resolve().parent

if __name__ == '__main__':
    snapshot_download('Systran/faster-whisper-small', local_dir=ROOT / 'models/small')
    snapshot_download('k2-fsa/sherpa-onnx-streaming-zipformer-korean-2024-06-16', local_dir=ROOT / 'models/sherpa-ko')
    if "--rules" not in sys.argv:
        download_judge()
