# 통합 변경 기록

## 원본 비교

- feat-meeting-pipeline-integration ZIP을 기반으로 사용.
- feat-stt ZIP의 `stt/`와 통합 브랜치 `stt/`는 파일 단위 동일.
- feat-realtime-embedding-judge ZIP의 `handoff/`와 통합 브랜치 `handoff/`는 파일 단위 동일.
- 따라서 위 두 디렉터리는 원본을 유지하여 중복 파일을 만들지 않음.
- 이전 `meeting_rag_poc_full.zip`의 `src/`를 `rag_core/`에 가져옴. 기존 임베딩, 청킹 및 LLM API를 재사용.

## 연결 구조

1. UI는 회의 ID 및 문서의 원문 페이지를 세션 snapshot으로 보관.
2. 별도 STT CLI 프로세스가 sherpa 초안 및 Whisper 확정 이벤트를 전달.
3. 기존 STTAdapter가 초안 교체 및 정본 수정 처리.
4. analysis_worker가 팀 판단/임베딩 모듈을 호출. 규칙 판단은 사용자가 명시한 경우에만 실행.
5. should_analyze=True의 확정 발언은 RAG 큐에 전달. 최근 확정 발언 최대 3개를 문맥으로 제공.
6. rag_worker가 회의별 문서를 BGE-M3로 색인하고 ChromaDB에서 검색. 검색 질의와 LLM 지시문을 분리.
7. Qwen3가 제공된 자료를 바탕으로 답변 생성. 유효한 자료 번호와 검색 원문을 근거 카드로 변환.
8. 세션 ID와 최신 정본 텍스트를 검사하여 늦은 결과를 제외. 정본 수정 시 이전 카드 제거.

## 검증 결과

- 전체 Python 파일 compileall: 통과.
- 팀 STT fake engine 23개: 통과.
- 신규 RAG 7개: 통과 (원문 페이지/인용, 검색 후보, 인용 번호, Ollama 추론 제거, 모의 DB 연동, 실제 JSONL 재생 프로세스, 규칙 판단 프로세스).
- Qt UI, 실제 ChromaDB, 실제 Ollama, GPU/마이크, 팀 MediaPipe 모델: 이 환경에서 실행 불가 또는 미검증. 실제 설치 후 확인 필요.

## 범위

현재는 통합 PoC이며 운영 제품으로 검증된 상태가 아님. 사용자 종료 시 처리 중인 마지막 발언과 분석은 유실될 수 있음. 장시간 회의에서는 큐 포화, 오디오 누락, 응답 지연을 측정해야 함. 현재 RAG는 세션별 메모리 인덱스이고 자동 영구 저장/결정 이력/의미적 출처 검증은 추후 작업임.
