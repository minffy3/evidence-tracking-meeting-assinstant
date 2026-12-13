"""실제 실행 전 로컬 패키지와 모델 상태를 확인한다 (다운로드하지 않음)."""
import argparse
import importlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['live', 'qa', 'rules', 'replay'], nargs='?', default='live')
    mode = parser.parse_args().mode
    packages = ['PySide6', 'numpy', 'pypdf', 'docx', 'requests']
    if mode != 'replay':
        packages.append('chromadb')
    if mode in ('live', 'rules'):
        packages.extend(['faster_whisper', 'silero_vad', 'sherpa_onnx', 'sounddevice'])
    if mode == 'live':
        packages.extend(['mediapipe.tasks.python.retrieval', 'mediapipe.tasks.python.decision'])
    errors = []
    for package in packages:
        try:
            importlib.import_module(package)
            print('OK:', package)
        except Exception as error:
            errors.append(f'{package}: {error}')
    if mode in ('live', 'rules'):
        paths = [ROOT/'models/small', ROOT/'models/sherpa-ko']
        if mode == 'live':
            paths.append(ROOT/'handoff/models/embeddinggemma-2-text-270m.litertlm')
        for path in paths:
            if path.exists():
                print('OK:', path)
            else:
                errors.append('모델 경로 없음: ' + str(path))
    if mode != 'replay':
        try:
            from rag_core.ollama_client import check_server
            from rag_core import config
            names = check_server()
            print('Ollama models:', ', '.join(names))
            for name in (config.CHAT_MODEL, config.EMBED_MODEL):
                if name not in names and name + ':latest' not in names:
                    errors.append('Ollama 모델 없음: ' + name)
        except Exception as error:
            errors.append('Ollama 연결 실패: ' + str(error))
    for error in errors:
        print('FAIL:', error)
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
