# 회의 어시스턴트 · 로컬 통합본

UI가 팀 전사·임베딩·판단 기능의 기존 출력에 맞춰 동작하도록 연결함.
원격 저장소에는 이 통합본을 업로드하지 않음.

## 먼저 실행하기

Windows에서는 `run_local_windows.bat`를 실행함. 첫 실행에 최소 의존성을 설치함.
기본 모드는 **모델 없이 팀 출력 형식을 재생하는 연결 검증**임. 실제 음성 인식이나 모델 판단을 수행하지 않음.
회의 시작을 누르면 초안→확정 교체와 미확정 발화, 판단 결과 표시를 확인할 수 있음.
이 모드의 임베딩은 2차원 검증 데이터이며 실제 모델 임베딩이 아님.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-local.txt
.venv\Scripts\python.exe run_local.py --mode replay
```

macOS/Linux에서는 `.venv/bin/python`을 사용함.

이전 UI의 근거 카드 4개 시연은 별도 데모로 유지함.

```bash
python run_local.py --mode demo
```

## 실제 팀 기능 실행

모델을 사용하는 라이브 실행은 추가 패키지와 **이미 내려받은 로컬 모델 파일**이 필요함.
아래는 가상환경을 활성화한 터미널에서 실행함.

```bash
python -m pip install -r requirements-local.txt
python -m pip install -r stt/requirements-stt.txt
python -m pip install -r handoff/requirements.txt
python run_local.py --mode live --device cpu --whisper-model "models/small" --sherpa-model "models/sherpa-ko" --embedding-model "handoff/models/embeddinggemma-2-text-270m.litertlm"
```

기본 입력은 마이크임. `--mic-index 번호`로 장치를 선택함.
기존 오디오 파일을 시험하려면 위 명령에 `--audio "local_data/sample.wav"`를 추가함.
실행 중 자동으로 모델을 다운로드하지 않음.
모델 준비 방법과 상세 환경 조건은 [팀 STT 설명](stt/README.md)과 `handoff/download_model.py`를 참고함.

**현재 이 통합 환경에는 모델 파일과 마이크가 없어 실제 모델 추론·실제 음성 인식은 검증하지 못함.**
패키지 설치와 실행 시 MediaPipe의 `retrieval`·`decision` API 및 해당 모델 지원 여부를 실제 팀 환경에서 확인해야 함.
프로세스 준비·실행 오류는 UI와 콘솔로 안내함.

## 구현 범위와 남은 부분

| 항목 | 상태 |
| --- | --- |
| 세 브랜치 파일 병합 | 완료함. |
| 팀 STT 원본 이벤트 → UI | UI 측 어댑터로 연결함. |
| 초안 여러 개 → Whisper 정본 교체 | supersedes와 시간 중첩을 해석함. |
| 미확정 발화 | 확정으로 승격하지 않고 미확정으로 표시함. |
| 확정문 → 팀 임베딩·판단 API | 별도 프로세스 호출 코드를 연결함. 실제 모델 실행 검증은 남아 있음. |
| 판단 결과 표시 | 발언 아래에 유형과 후속 분석 필요 여부를 표시함. |
| 근거 문서 검색·충돌 판단·카드 생성 | 팀 저장소에 해당 구현이 없어 미연결 상태임. |
| 화자 분리 | 현재 STT는 speaker=null을 전달하므로 이름을 생성하지 않음. |

`ANALYZE`는 충돌이 있다는 뜻이 아니라 **후속 LLM/RAG 검토가 필요하다는 뜻**임.
문서를 등록해도 현재 통합 모드에서는 색인이나 근거 검색을 수행하지 않음.
실제 근거가 없는 판단 결과를 근거 카드로 변환하지 않음.

## 문서와 테스트

- [로컬 통합 상세](LOCAL_INTEGRATION.md): 연결 규칙·모듈 경계·제약을 설명함.
- [UI 문서](MeetingAssistant_v0_4_0/README.md): 기존 UI·카드 데모를 설명함.

```bash
python -m unittest discover -s MeetingAssistant_v0_4_0/tests -v
python -m unittest discover -s tests_local -v
cd stt
python -m unittest discover -s tests -v
```

Linux에서 화면 없이 검증하려면 `QT_QPA_PLATFORM=offscreen`을 설정함.
Windows의 마이크·실제 바탕화면 팝업은 Windows에서 별도로 확인해야 함.
