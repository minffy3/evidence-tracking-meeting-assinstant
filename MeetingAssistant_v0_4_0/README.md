# 회의 도우미 · 전사와 근거 확인

Python + PySide6로 구현한 회의 보조 데스크톱 UI임. 현재 버전은 **0.4.0**임.
초기 화면, 문서 가져오기, 전사 교정 표시, 근거 비교 카드, 읽음 표시, 최소화 팝업을 제공함.

**기본 실행은 90초 데모임. 실제 마이크·STT·화자 분리·분류·RAG·LLM은 팀원 코드 연결이 필요함.**
문서를 가져오면 텍스트와 페이지를 읽어 원문을 보여줌. 실제 검색 색인과 검색은 아직 구현하지 않음.

## 빠른 실행

Python 3.10 이상을 사용함. Windows에서는 clone/압축 해제 후 `run_windows.bat`를 실행함.
첫 실행 시 의존성 설치를 위한 인터넷이 필요함.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

macOS/Linux에서는 다음과 같이 실행함.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

**예시 문서 불러오기 → 회의 시작** 순서로 시연함. 22·31·47·78초에 카드 4개가 도착하고 90초에 종료함.
직접 넣은 문서는 원문 확인에 사용함. 예시 문서가 없으면 해당 문서를 참조하는 데모 카드는 표시하지 않음.

## 팀원이 먼저 읽을 문서

| 자료 | 설명 |
| --- | --- |
| [팀 연결 가이드](docs/INTEGRATION.md) | 역할 분담, 문서 전달, STT/RAG 연결 순서와 규칙을 설명함. |
| [데이터 규격](docs/DATA_CONTRACT.md) | 전사·문서·카드 필드 및 ID 규칙을 정의함. |
| [프로그램 구조](docs/ARCHITECTURE.md) | 파일 역할과 데이터 흐름을 설명함. |
| [백엔드 예제](examples/team_backend.py) | worker 연결용 실행 골격을 제공함. 실제 모델은 포함하지 않음. |
| [UI 동작 설명](docs/DEMO.md) | 카드·읽음·팝업 동작과 시연 방법을 설명함. |
| [기여 방법](CONTRIBUTING.md) | 브랜치, 검증, 공유 범위를 설명함. |

## 팀 백엔드 선택 실행

```bash
python app.py --backend examples.team_backend:create_backend
```

예제는 회의 시작 후 worker 연결을 기다리며 자동 전사나 카드를 생성하지 않음.
팀 구현은 `BackendBase`를 상속하고 인수 없는 `create_backend()`에서 인스턴스를 반환함.
구현한 모듈 이름으로 `--backend 팀모듈:create_backend`를 지정함.
Windows도 `run_windows.bat --backend examples.team_backend:create_backend`로 인수를 전달함.

## 검증

```bash
python -m unittest discover -s tests -v
```

Linux에서는 `QT_QPA_PLATFORM=offscreen`으로 화면 없이 검증함.
GitHub Actions는 Python 3.10·3.12에서 동일 테스트를 실행하도록 구성함.
Windows 바탕화면 팝업과 트레이는 Windows 환경에서 별도 확인이 필요함.

## 현재 범위

- TXT·MD·텍스트 PDF·DOCX를 지원함. 스캔 PDF의 OCR은 지원하지 않음.
- 전사·카드·읽음 상태를 메모리에 보관함. 영구 저장은 구현하지 않음.
- 문서화·회의 요약·결정 승인은 현재 범위에 포함하지 않음.
- 최소화 상태에서도 앱은 실행함. 프로그램을 종료하면 팝업도 종료함.
- 색상은 `theme.py`, 예시 데이터는 `demo_data.json`에서 수정함.
