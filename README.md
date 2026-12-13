# Meeting Assistant v0.5.0 — 로컬 통합 PoC

회의 음성을 실시간 자막으로 보여 주고 확정 발언을 분석해 과거 회의록의 근거를 표시하는 데스크톱 앱입니다. 같은 UI에서 문서를 직접 질문할 수도 있습니다.

## 1. Windows 설치 (최초 1회)

1. [Python 3.11](https://www.python.org/downloads/)을 설치합니다. Windows Python Launcher를 함께 설치하세요.
2. [Ollama](https://ollama.com/download/windows)를 설치하고 실행합니다.
3. ZIP 압축을 풀고 폴더에서 `setup.bat`을 실행합니다. Python 라이브러리와 모델을 내려받습니다. 인터넷이 필요한 단계입니다.
4. 설치 완료 후 `start.bat`을 실행합니다. 기본값은 CPU STT + 팀 판단 모델 + 로컬 Ollama RAG입니다.

3060 Ti 8GB 기준으로 우선 STT를 CPU에 두어 Ollama와 GPU 경합을 줄였습니다. GPU STT는 아래 선택 옵션으로 직접 비교하세요. Python 설치나 모델 다운로드가 실패하면 콘솔 오류를 확인하세요.

### 빠른 확인 (PowerShell에서, 프로젝트 폴더 기준)

| 모드 | 설치 | 실행 |
|---|---|---|
| 실제 마이크 + 팀 모델 + RAG | `./setup.bat` | `./start.bat` |
| 문서만 질문 (STT 없음) | `./setup.bat qa` | `./start.bat qa` |
| 팀 판단 모델 대신 명시적 규칙 판단 | `./setup.bat rules` | `./start.bat rules` |
| 모델 없는 연결 재생 | `./setup.bat replay` | `./start.bat replay` |

재생 모드는 실제 음성 인식·임베딩·LLM이 아닙니다. 가상 발언과 키워드 검색을 사용합니다. 규칙 모드는 실제 STT와 RAG를 사용하지만 팀의 EmbeddingGemma 판단 모델을 실행하지 않습니다. 팀 모델은 기본 실행 모드입니다.

설치 상태 확인:

```powershell
.venv\Scripts\python.exe check_env.py live
```

`live` 대신 `qa`, `rules`, `replay`도 지정할 수 있습니다. 이 검사는 모델 추론 성공이나 실시간 성능을 보장하지 않습니다.

## 2. 사용 방법

- 첫 화면에서 회의 이름을 입력합니다.
- `문서 넣기`로 과거 회의록(MD, TXT, DOCX, 텍스트 PDF)을 선택합니다. `예시 문서 불러오기`를 누르면 가상 샘플을 선택할 수 있습니다.
- 회의 시작: 문서를 자동 분할 및 임베딩하고 마이크 또는 파일 STT를 시작합니다. 색인 준비 중에도 전사 작업이 진행됩니다.
- 왼쪽 화면은 sherpa 초안 → Whisper 확정 전사를 보여 줍니다. 오른쪽 근거 카드는 판단 모델이 분석 필요로 분류하고 LLM이 인용한 자료를 표시합니다. 카드를 열어 원문을 확인하세요.
- 상단 `문서 질문`: 수동으로 회의록에 질문합니다. 답변 및 검색 원문을 표시합니다. 회의 중 또는 Q&A 전용 모드에서 사용합니다.
- 상단 `전사 저장`: 현재 화면에 남은 확정 전사만 Markdown으로 저장합니다. 화자가 미확인인 경우 그대로 표시합니다. 정식 AI 생성 회의록은 아닙니다.
- 회의 종료 시 진행 중인 전사/분석이 잘릴 수 있습니다. 오디오 파일 자연 종료는 남은 분석을 처리한 뒤 종료하도록 연결했습니다.

`sample/`에는 가상 회의록 6개가 있습니다. `sample_answers.md`는 평가용 정답지이므로 검색 문서에 등록하지 마세요. `examples_data/replay_schedule.md`는 가상 일정 재생 전용입니다.

예시 질문: `근거 적절성 90% 목표가 제안된 날짜와 확정된 날짜는 언제인가요?`

## 3. 선택 실행 옵션

가상환경의 Python을 직접 사용하면 세부 설정을 지정할 수 있습니다. Windows PowerShell 예시:

```powershell
# 실제 파일 재생 (실시간 속도)
./start.bat --audio "C:\audio\meeting.wav"
# CUDA STT (CUDA/cuDNN 및 CTranslate2 호환 환경 필요)
./start.bat --device cuda
# 마이크 목록 확인
.venv\Scripts\python.exe stt/cli.py --list-devices
# 특정 마이크 선택
./start.bat --mic-index 1
```

파일 입력에서 일시정지는 지원하지 않습니다. 규칙 모드에서 옵션이 필요하면 아래 직접 명령에 `--audio`, `--device`, `--mic-index`를 추가합니다.

```powershell
.venv\Scripts\python.exe run_local.py --mode live --judge rules --device cpu --whisper-model models/small --sherpa-model models/sherpa-ko
```

Linux에서는 Python 3.11 가상환경을 만들어 `pip install -r requirements-live.txt`, `python download_models.py`를 실행하고 `run_local.py`에 위와 같은 모델 경로를 전달합니다. Ollama 모델은 `ollama pull qwen3:4b`, `ollama pull bge-m3`로 준비합니다. OS별 오디오 드라이버 및 라이브러리 설치는 별도입니다.

### 팀 판단 모듈 설치 오류

`handoff/meeting_realtime`는 팀 원본 그대로입니다. `mediapipe.tasks.python.retrieval`과 `mediapipe.tasks.python.decision`을 제공하는 팀 개발 환경과 모델이 필요합니다. 일반 MediaPipe 버전이 이 API를 제공하지 않을 수 있습니다. `check_env.py live`에서 해당 모듈이 실패하면 팀원이 사용한 패키지/버전을 확인하세요. 임시로 `setup.bat rules` / `start.bat rules`를 선택할 수 있습니다. 자동으로 대체하지 않으므로 어떤 모드를 실행하는지 구분됩니다.

## 4. 코드 구조

```text
MeetingAssistant_Unified/
├── run_local.py                       # 앱 실행 및 모델 경로
├── MeetingAssistant_v0_4_0/
│   ├── app.py                         # 기존 Qt UI + 질문/전사 저장
│   ├── documents.py                   # 팀 문서 읽기/원문 뷰어 연동
│   └── local_integration/
│       ├── backend.py                 # 세션 및 작업 큐 / 프로세스 연결
│       ├── stt_adapter.py             # 팀 STT JSONL → UI 규격
│       ├── analysis_worker.py         # 팀 판단/임베딩 프로세스
│       ├── rule_judge.py              # 선택 가능한 규칙 판단
│       └── rag_worker.py              # RAG 검색·답변 프로세스
├── stt/                               # 팀 STT 원본
├── handoff/meeting_realtime/          # 팀 EmbeddingGemma 판단/임베딩 원본
├── rag_core/
│   ├── session_search.py              # 문서 색인·검색·근거 카드 변환
│   ├── ollama_client.py               # Ollama HTTP API
│   ├── documents.py                   # 기존 RAG Chunking
│   ├── config.py                      # 모델, 문맥, 검색 설정
│   ├── rag.py, store.py                # 기존 PoC 함수 보존(현재 GUI는 session_search 사용)
├── sample/                            # 가상 회의록
├── tests_local/                       # 통합 연결 테스트
├── setup.bat / start.bat
└── check_env.py
```

## 5. 기술적 결정 및 한계

- 기존 팀 STT·판단 파일은 수정하지 않았습니다. `local_integration`과 RAG 모듈에 연결 코드를 추가했습니다.
- 팀 EmbeddingGemma 벡터는 발언 판단/진단에 사용하고, BGE-M3는 검색 인덱스/검색 질문에 사용합니다. 다른 벡터 공간을 섞지 않습니다.
- STT, 판단, RAG를 독립 프로세스로 운영합니다. RAG 작업 대기열(32), 판단 대기열(128)이 가득 차면 새 자동 분석을 생략하고 오류를 표시합니다. STT를 중단하지 않는 정책입니다. 큐 초과가 반복되면 모델 성능과 부하를 조절해야 합니다.
- 현재 GUI는 **회의별 메모리 ChromaDB 인덱스**를 사용합니다. 선택한 문서만 색인합니다. 새 세션에서는 다시 색인합니다. 이전 Streamlit PoC의 영구 DB를 자동으로 이전하지 않으며 원래 회의록 파일을 다시 넣으면 됩니다. UI 문서 목록은 앱 종료 후 자동 저장되지 않습니다.
- 기존 결정과 신규 제안·확정을 완벽히 구분하는 구조화된 이력 관리 및 인용 사실 일치 검증은 아직 없습니다. 카드에는 원문 및 출처를 보존하지만 LLM이 잘못 인용할 수 있습니다. `ANALYZE`는 충돌이 확인됐다는 뜻이 아닙니다.
- 재생과 실제 모델 실행을 분리했습니다. 추론 태그 제거 및 프롬프트 개선을 적용했으나 답변의 모순을 완전히 방지할 수 없습니다.
- 팀 STT는 화자 분리를 제공하지 않습니다. 회의록 자동 생성은 이번 범위에서 제외했습니다.
- 실행 시 모델 자동 다운로드를 제한하고 Chroma 익명 telemetry를 비활성화하는 설정을 추가했습니다. Ollama 주소는 loopback으로 고정했습니다. 완전한 폐쇄망 보안 보증은 아니므로 실제 장비에서 네트워크 차단 검증을 해야 합니다. 팀 모듈 로그에 발언 일부가 나타날 수 있으므로 민감한 회의는 보안 규정에 따라 사용하세요.

## 6. 검증

이 작성 환경에서 Python 문법 검사, 팀 STT 가짜 엔진 테스트 23개, 신규 RAG 연결 테스트 7개를 통과했습니다. PySide6·ChromaDB 실제 설치는 이 환경에서 패키지를 구하지 못해 실패했고, GPU/마이크/Ollama/MediaPipe 실제 모델 추론은 검증하지 않았습니다. 모델 파일은 ZIP에 포함하지 않았습니다.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests_local -p test_rag_product.py -v
.venv\Scripts\python.exe -m unittest discover -s tests_local -p test_local.py -v
.venv\Scripts\python.exe -m unittest discover -s MeetingAssistant_v0_4_0/tests -v
```

STT 테스트는 `stt/` 디렉터리에서 `python -m unittest discover -s tests -v`를 실행합니다.

다음 검증은 실제 Windows 장비에서 replay → qa → live 순서로 진행하세요. 상세 변경 기록은 `INTEGRATION_NOTES.md`, 팀 통합 브랜치 원본의 역사적 설명은 `LOCAL_INTEGRATION.md`에 있습니다.
