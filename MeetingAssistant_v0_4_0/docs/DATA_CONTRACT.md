# 데이터 규격

Python dict를 Qt Signal로 전달함. HTTP 서버나 WebSocket은 기본 구성에 포함하지 않음.
타입 정의와 검증은 `contracts.py`에서 확인함.

## 회의 시작 입력

UI는 다음 입력으로 `prepare_session(session)`을 호출한 후 `start()`를 호출함.

```python
{
    "session_id": "회의마다_생성한_UUID",
    "title": "배포 일정 조정 회의",
    "documents": [
        {
            "id": "doc-meeting",
            "name": "11월 20일 회의록.pdf",
            "pages": ["1쪽 원문", "2쪽 원문", "3쪽 원문"],
            "is_demo": False,
            "page_label": "쪽"
        }
    ]
}
```

실제 가져온 문서에는 로컬 `path`도 포함함. 외부 서버가 그 경로에 접근할 수 있다고 가정하면 안 됨.
서버 분리 시 텍스트 전달이나 별도 파일 업로드 규격으로 변환함.
색인에는 UI가 준 문서 ID를 그대로 보관함. `pages[0]`은 카드의 `page=1`에 대응함.
PDF는 실제 페이지를 유지함. TXT·MD·DOCX는 한 텍스트 구역으로 추출함.

## 전사 결과 → transcript_updated(dict)

```python
{
    "session_id": "회의마다_생성한_UUID",
    "id": "u-007",
    "start_seconds": 44,
    "speaker": "화자 1",
    "text": "그럼 배포는 11월 30일 오후로 확정하겠습니다.",
    "is_final": True
}
```

| 필드 | 규칙 |
| --- | --- |
| `id` | 발화를 구분함. 교정 전후 동일 ID를 유지함. |
| `start_seconds` | 회의 시작 기준 0 이상의 유한한 초를 사용함. 문자열·bool은 허용하지 않음. |
| `speaker` | 선택 문자열임. 결과가 없으면 생략하거나 빈 문자열을 사용함. |
| `text` | 비어 있지 않은 전사문을 사용함. |
| `is_final` | Python bool을 사용함. 미확정 False, 교정 완료 True로 전달함. |
| `session_id` | 실제 연결에서 현재 회의 ID를 반드시 전달함. UI만 기존 데모 호환으로 생략을 허용함. |

UI는 같은 발화 ID를 덮어씀. 원본·교정 이력은 백엔드에서 별도 보존함.
여러 번 확정 결과를 보내면 RAG가 재실행될 수 있으므로 중복·수정 정책이 필요함.

## 카드 결과 → card_updated(dict)

```python
{
    "session_id": "회의마다_생성한_UUID",
    "id": "card-003",
    "utterance_id": "u-007",
    "topic": "배포 일정",
    "question": "배포 일정이 변경됐나요?",
    "reason": "현재 발언과 등록된 일정이 달라요.",
    "existing_label": "등록된 일정",
    "existing_value": "11월 27일",
    "current_label": "현재 발언",
    "current_value": "11월 30일",
    "quote": "배포일은 11월 27일로 확정한다.",
    "document_id": "doc-meeting",
    "page": 3
}
```

위 필드는 session_id를 제외하면 모두 필수임. 실제 연결에서는 session_id도 필수로 취급함.
`page`는 1 이상의 정수이며 문서의 페이지/구역 수를 넘을 수 없음.
현재 카드 하나에 발화 하나와 문서 한 곳을 연결함. 복수 근거·발화 직접 표시는 확장이 필요함.
여러 발화를 문맥으로 사용해도 `utterance_id`는 카드를 발생시킨 대표 발화로 지정함.
근거가 없으면 문서 위치를 만들어내지 않고 카드 발행을 생략함.
같은 카드 ID는 갱신으로 처리함. 새로 바뀐 사건을 다시 알리려면 새 카드 ID를 사용함.
새 ID 사이의 의미 중복은 UI가 판단하지 않으므로 백엔드에서 제거함.

## 나머지 Signal

| Signal | 의미 |
| --- | --- |
| `reset()` | 시작 시 기존 전사·카드·사용자 상태를 초기화함. |
| `state_changed(str)` | running / paused / stopped를 전달함. |
| `processing_changed(str)` | 표시할 처리 상태를 전달함. |
| `elapsed_changed(int)` | 회의 진행 시간을 초 단위로 전달함. |
| `error_occurred(str)` | 간단한 오류를 화면과 콘솔에 전달함. |

문서 없는 회의도 허용함. 등록 문서를 참조하는 카드는 문서가 있을 때만 발행함.
