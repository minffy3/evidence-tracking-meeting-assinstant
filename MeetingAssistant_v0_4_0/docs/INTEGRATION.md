# 팀 연결 가이드

## 담당 구분

| 담당 | 입력 | 출력 |
| --- | --- | --- |
| 전사·교정 | 오디오와 현재 session_id를 입력받음. | 발화 ID·시간·화자·텍스트·확정 여부를 전달함. |
| 분류·문맥 | 확정 발화와 앞선 대화를 입력받음. | 발화 유형, 검색 질의, 관련 발화 ID를 전달함. |
| RAG·비교 판단 | 질의와 문서 색인을 입력받음. | 실제 근거, 문서 ID·페이지, 비교 내용을 전달함. |
| 통합 백엔드 | UI 제어와 worker 결과를 입력받음. | 실행 상태와 UI 규격의 결과를 전달함. |
| UI | 정해진 dict와 Signal을 입력받음. | 화면·알림·읽음 상태를 관리함. |

분류·검색·판단에 사용할 내부 모델은 UI에서 강제하지 않음.

## 1. 연결 골격 실행

```bash
python app.py --backend examples.team_backend:create_backend
```

예제는 시간·상태·결과 전달 통로만 구현함. 마이크·모델·검색은 포함하지 않음.
예제를 별도 팀 모듈로 복사해 확장함. 기본 `python app.py`는 기존 데모를 실행함.
`BackendBase`를 상속하고 `start()`, `toggle_pause()`, `stop()`을 구현함.
인수 없는 factory에서 백엔드를 반환함. UI는 `MeetingWindow(backend=...)`로 주입받음.

## 2. worker와 통합 백엔드 연결

다음은 팀 worker가 해당 Signal/Slot을 구현했다는 전제의 배선 예시임.
아래 worker 클래스들은 이 저장소에 구현되어 있지 않음.

```python
# backend는 TeamBackend를 확장한 인스턴스임.
backend.session_prepared.connect(index_worker.prepare_session)
stt_worker.transcript_ready.connect(backend.receive_transcript)
backend.final_transcript_ready.connect(rag_worker.process_final_transcript)
rag_worker.card_ready.connect(backend.receive_card)
backend.pause_requested.connect(stt_worker.set_paused)
backend.pause_requested.connect(rag_worker.set_paused)
backend.stop_requested.connect(stt_worker.stop_session)
backend.stop_requested.connect(rag_worker.stop_session)
```

실제 worker는 적절한 스레드/프로세스에서 시작함. 위 배선만으로 별도 스레드에서 실행되지는 않음.
Qt worker는 QObject + @Slot을 사용하고 worker thread로 이동한 뒤 Signal로 호출함.
worker에서 GUI 위젯을 직접 조작하지 않음. 결과를 backend로 보내고 UI Signal로 표시함.
긴 추론이나 별도 서버는 프로세스/API 연결 계층을 사용할 수 있음.

## 3. 문서 검색 준비

UI는 `prepare_session()`에 문서 원문과 ID를 전달함.
예제는 `start()`에서 `session_prepared`로 독립 복사한 세션을 worker에 전달함.
worker는 청킹·임베딩·색인과 검색 준비 완료 여부를 관리해야 함.
준비 전에 도착한 확정 발화는 보관 후 처리하거나 준비 중임을 표시함.
상태 표시는 `processing_changed`로 전달함. 예제에는 색인 대기 큐가 없음.
청크에는 chunk_id, document_id, page, 원문 범위를 보존하도록 권장함.
현재 문서 ID는 경로에서 만들어짐. 영구 색인에는 내용 해시나 버전도 함께 관리해야 함.

## 4. 전사·교정 연결

미확정 발화는 `is_final=False`로 표시함. 교정 후 같은 ID로 True를 전달함.
예제의 `final_transcript_ready`는 True인 결과만 분류/RAG로 넘김.
원본을 보존하고 검색에는 최근 확정 발화 2~3개를 붙이는 방식부터 비교 실험하도록 권장함.
문맥을 합치더라도 각 원본 발화 ID는 유지함. 짧은 조각이나 '그런데' 단독 검색 여부는 분류 단계에서 결정함.
예제는 확정 결과 중복 제거와 수정 버전 관리를 구현하지 않음.
반복 확정 결과를 보내면 재분석·기존 카드 수정 정책을 추가해야 함.

## 5. 회의 상태와 종료

- worker가 작업 시작 시 받은 session_id를 결과에 붙임. 완료 시 현재 ID로 바꾸어 붙이면 안 됨.
- 예제는 다른 세션 및 paused/stopped 상태의 결과를 무시함. 일시정지 결과 재생 큐는 없음.
- `pause_requested`를 받아 실제 녹음·작업 처리의 정지 범위를 구현함.
- `stop_requested`를 받아 취소 요청을 전달함. 예제 자체에는 모델 worker 취소·정리가 없음.
- 종료 시 worker 정리 경로를 팀 코드에 추가함. UI를 오래 막는 대기는 피함.
- `error_occurred`로 간단한 오류를 전달하고 상세 예외는 팀 로그에 남김.

기존 MockBackend는 session_id 없이도 호환함. 실제 TeamBackend는 ID 없는 결과를 거부함.

## 권장 통합 순서

1. 실제 발화와 동일 ID의 교정을 UI에 표시함.
2. 문서 한 개를 색인해 정확한 문서 ID·페이지로 카드 한 개를 표시함.
3. 분류와 앞선 발화 문맥을 연결함.
4. 최소화 팝업·읽음 동작을 확인함.
5. 지연·중복 결과, 일시정지·종료·새 회의 전환을 확인함.

데이터 규격, 분류 출력 형식, 색인 준비 시점, 발화 재처리, 카드 갱신, 일시정지 범위를 먼저 합의함.
