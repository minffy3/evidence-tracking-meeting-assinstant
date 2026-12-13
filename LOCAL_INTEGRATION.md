> 이 문서는 팀 통합 브랜치의 원래 연결 상태를 보존한 역사적 기록입니다. 현재 v0.5.0의 RAG 연결·실행 방법은 README.md 및 INTEGRATION_NOTES.md를 확인하세요.

# 로컬 통합 기록

## 작업 기준

로컬 브랜치 `integration/local-meeting-assistant`에서 다음 세 브랜치를 병합함.

| 팀 브랜치 | 기준 커밋 |
| --- | --- |
| feat/meeting-assistant-ui | 491ba93469fd7a87d8439628c59ec07f62dc1766 |
| feat/stt | e3e037c9fa9ac89a29eb46c26b236d500fe60fe0 |
| feat/realtime-embedding-judge | 992881ea662b49c6238db1b0ae777d3d6737ad92 |

원격 dev/main·기능 브랜치는 수정하지 않음. 팀원 `stt/`, `handoff/` 소스는 변경하지 않음.
연결을 위한 수정은 UI와 로컬 실행기에만 적용함.

## UI에서 맞춘 전사 규칙

팀 원본은 meeting_id, source, utterance_id, start_ms/end_ms, type, speaker, text를 사용함.
UI 전사 데이터 형식에 팀을 맞추지 않고 `local_integration/stt_adapter.py`에서 변환함.

| 팀 출력 | UI 처리 |
| --- | --- |
| meeting_id | UI 회의 시작 시 같은 값을 팀 CLI의 --meeting-id로 전달함. |
| source + utterance_id | sherpa:1, whisper:1처럼 구분함. 소스별 숫자 ID 충돌을 방지함. |
| start_ms / end_ms | 초 단위 표시 값으로 변환함. |
| partial / draft | 교정 중 상태로 표시함. 분석에 넘기지 않음. |
| final + source=whisper | 정본으로 표시하고 임베딩·판단에 전달함. |
| final.supersedes | 여러 초안을 삭제하고 정본으로 대체함. |
| drop | 화면의 해당 초안을 제거함. |
| unconfirmed | 미확정으로 표시함. 확정문으로 간주하지 않음. |
| speaker=null | 화자 이름을 비워 두며 가짜 화자를 부여하지 않음. |

정본 도착 후 늦은 partial이 다시 중복 표시되지 않도록 시간 중첩을 확인함.
정본 순서가 늦어져도 발언 시작 시간 기준으로 표시함.
완전히 동일한 정본은 중복 분석하지 않음. 수정된 정본은 다시 분석하되 이전 분석 결과의 늦은 표시를 제외함.
원본 STT 이벤트의 영구 저장은 추가하지 않음.

## 팀 판단 API와 UI 표시

`analysis_worker.py`는 팀의 TranscriptChunk, RealtimeJudge, RealtimeEmbedder를 그대로 사용함.
TranscriptChunk의 text·chunk_id·timestamp·speaker에 정본 정보를 전달함.
`judge.judge()`에 같은 정본이 중복되지 않도록 보관한 최근 발화 문맥을 전달함.
문맥 적용 여부와 조건별 확률·분류는 팀 RealtimeJudge가 결정함.

JudgeResult와 EmbedResult는 dataclass 원본 필드를 유지해 dict로 반환함.
UI에는 분류명과 should_analyze를 표시하고, 확률·벡터 전체는 backend.analysis_results에 보관함.
벡터 차원을 하드코딩하지 않으며 실제 결과의 dim을 유지함.

## 실행 구조

- UI: Qt 메인 프로세스로 실행함.
- 전사: 팀 `stt/cli.py`를 별도 프로세스로 실행함. 원래 CLI 코드는 수정하지 않음.
- 판단·임베딩: UI 쪽 worker 프로세스에서 팀 API를 실행함.
- 통신: UTF-8 JSON Lines를 사용함. UI에는 Qt Signal로 전달함.
- 처리 순서: 분석 요청을 한 번에 하나씩 보내고 대기열은 최대 128개로 제한함.
- 대기열 초과: 조용히 발화를 버리지 않고 오류를 안내하며 종료함.

모델 로딩이 오래 걸려도 UI 이벤트 루프에서 로딩하지 않음.
앱 종료·회의 재시작 시 이전 프로세스의 결과가 새 세션으로 들어오지 않도록 분리함.

## 종료·일시정지 정책

- 종료는 프로세스를 중단함. 사용자 종료 시 아직 처리 중이거나 대기 중인 발화는 완료를 보장하지 않음.
- 오디오 파일이 자연스럽게 끝나면 STT가 flush한 정본과 남은 분석까지 처리한 뒤 종료함.
- 마이크·검증 재생 모드는 STT가 지원하는 p 명령으로 일시정지를 요청함.
- 일시정지 직전에 진행 중이던 모델 결과는 도착할 수 있음. 신규 분석 요청은 재개까지 대기함.
- 팀 CLI는 파일 입력에서 stdin 명령을 받지 않으므로 해당 모드의 일시정지를 성공한 것으로 표시하지 않음.
- 실제 종료·재개 동작은 실제 모델과 OS 환경에서 추가 확인이 필요함.

## 후속 RAG 연결 지점

통합 백엔드는 session_prepared(dict), analysis_ready(dict), rag_requested(dict)를 제공함.
session_prepared에는 UI에서 받은 회의 문서가 포함됨. 현재 이를 자동 색인하지 않음.
analysis_ready는 모든 정본 분석 결과를 전달함. rag_requested는 should_analyze=True인 경우만 전달함.

```python
{
    "type": "analysis",
    "session_id": "현재 회의 ID",
    "transcript": {"id": "whisper:1", "text": "현재 확정문", "start_seconds": 1.0},
    "judge": {"should_analyze": True, "decision": "ANALYZE"},
    "embedding": {"vector": [], "dim": 0},
    "replay": False
}
```

위는 구조를 축약한 설명임. 실제 judge·embedding에는 팀 결과 전체가 들어감.
문서 검색·LLM 비교·근거 카드 생성 모듈이 추가되면 해당 출력에 맞는 UI 어댑터를 추가함.
현재 코드에서는 판단 결과를 충돌 판정이나 근거 카드로 생성하지 않음.

## 검증 범위

원본 팀 Reconciler 출력 변환, 실제 QProcess JSONL 배선, UI 초안 교체,
판단 결과 표시, 일시정지·재개·재시작·종료와 이전 UI 테스트를 모델 없이 검증함.
실제 모델 추론·음성 정확도·지연·임베딩 품질·RAG 정확도를 검증한 것은 아님.

### 로컬 검증 결과 · 2026-12-12

| 검증 | 결과 |
| --- | --- |
| 기존 UI·연결 테스트 | 22개 통과함. |
| 팀 STT 테스트 | 23개 통과함. |
| 새 로컬 연결 테스트 | 11개 통과함. |
| 팀원 stt/·handoff/ 원본 비교 | 각 기능 브랜치와 바이트 단위로 동일함. |
| Python 구문·문서 링크 | 검증 완료함. |

Linux Qt offscreen 환경에서 실행함. Windows 실기기 및 실제 모델 검증 결과는 포함하지 않음.
