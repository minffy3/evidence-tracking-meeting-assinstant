"""Download EmbeddingGemma 2 Text 270M (.litertlm) into handoff/models/."""

from pathlib import Path
from huggingface_hub import hf_hub_download

REPO_ID = "litert-community/embeddinggemma-2-text-270m-litert-lm"
FILENAME = "embeddinggemma-2-text-270m.litertlm"
MODELS_DIR = Path(__file__).resolve().parent / "models"


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = MODELS_DIR / FILENAME
    if target_path.exists():
        size_mb = target_path.stat().st_size / (1024 * 1024)
        print(f"Model already exists: {target_path} ({size_mb:.2f} MB)")
        return

    print(f"Downloading {REPO_ID}/{FILENAME} -> {MODELS_DIR} ...")
    downloaded = hf_hub_download(
        repo_id=REPO_ID,
        filename=FILENAME,
        local_dir=str(MODELS_DIR),
    )
    size_mb = Path(downloaded).stat().st_size / (1024 * 1024)
    print(f"Downloaded successfully: {downloaded} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
