# 프로그램 구조

| 파일 | 역할 |
| --- | --- |
| `app.py` | `MeetingWindow`에서 화면과 사용자 조작을 관리함. |
| `theme.py` | 기존 레트로 색상과 Qt 스타일을 정의함. |
| `documents.py` | 문서 원문을 별도 스레드에서 추출함. |
| `backend_base.py` | UI 연결용 Signal 및 실행 인터페이스를 정의함. |
| `backend.py` | `MockBackend`에서 JSON 시간표에 따라 데모를 재생함. |
| `contracts.py` | 데이터 타입과 수신 데이터 검증을 정의함. |
| `examples/team_backend.py` | worker 연결용 실행 골격을 제공함. |
| `demo_data.json` | 예시 회의·문서·전사·카드와 시각을 저장함. |
| `tests/` | UI 회귀 동작과 연결 인터페이스를 검증함. |

## 현재 구현된 흐름

`MockBackend`가 JSON 이벤트를 읽고 Qt Signal로 전사·카드를 전달함.
`on_transcript()`가 발화 ID별 전사문을 추가하거나 교체함.
`on_card()`가 카드 ID별 비교 카드를 추가하거나 갱신함.
문서 ID·페이지가 맞는 카드를 원문 뷰어와 연결함.

문서 입력은 `DocumentImportThread`가 담당함. 준비 화면의 `prepared_documents`를
회의 시작 시 `documents`로 복사하고 `prepare_session()`으로 백엔드에 전달함.
이 전달만으로 RAG 색인이 생성되지는 않음. 색인은 팀 worker에서 구현해야 함.

## 실제 기능 연결 후의 흐름

```mermaid
flowchart TD
    A[마이크 입력] --> B[전사·화자 분리·교정 worker]
    B --> C[UI 전사 표시]
    B --> D[확정 발화 분류·문맥 구성]
    E[등록 문서] --> F[청킹·임베딩·색인 worker]
    D --> G[RAG 검색·비교 판단]
    F --> G
    G --> H[카드 데이터 생성]
    H --> I[UI 카드·팝업]
```

그림에서 마이크·전사·분류·색인·RAG는 앞으로 연결할 부분임.
UI는 모델을 직접 호출하지 않으며 통합 백엔드가 단계별 실행을 조율함.

## UI 상태

- `transcripts`: 발화 ID별 최신 표시 데이터를 보관함. 원본 이력 저장소는 아님.
- `cards`: 카드 ID별 결과를 보관함.
- `card_states`: 확인 대기·나중에 확인·닫기 상태를 보관함.
- `unread_cards`: 아직 확인하지 않은 카드 ID를 보관함.
- `session_id`: 현재 회의를 식별함. 이 값이 다른 결과는 무시함.

같은 카드 ID 갱신은 읽음·펼침·닫기 상태를 유지하며 신규 알림을 다시 띄우지 않음.
팝업의 ×는 팝업만 숨기며 메인 카드의 읽음 상태를 바꾸지 않음.
읽음 처리는 결정 승인이나 문서 수정으로 연결하지 않음.
