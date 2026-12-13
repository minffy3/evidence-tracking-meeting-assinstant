"""한 곳에서 바꿀 수 있는 설정값."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_DIR = DATA_DIR / "chroma"
OLLAMA_URL = "http://127.0.0.1:11434"
CHAT_MODEL = "qwen3:4b"
EMBED_MODEL = "bge-m3"
COLLECTION_NAME = "meeting_notes_v1"
CHUNK_SIZE = 900
CHUNK_OVERLAP = 120
TOP_K = 5
MAX_FILE_MB = 10
MAX_CONTEXT_CHARS = 6500
# 검색 거리(distance)가 클수록 관련성이 낮습니다. 고정 임계값보다
# 근거 부족 여부를 원문과 함께 확인하는 PoC 방식을 채택합니다.
