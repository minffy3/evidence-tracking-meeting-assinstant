# 팀 기여 방법

기능별 브랜치에서 작업한 뒤 PR로 공유함.
전사·RAG는 별도 모듈에 두고 UI 접점은 `BackendBase`와 `contracts.py`로 유지함.
데이터 필드 변경 시 규격 문서와 연결 테스트도 수정함.
함수 기능 주석은 `…초기화함.`, `…전달함.`, `…갱신함.` 형식으로 작성함.

## PR 전 확인

```bash
python -m unittest discover -s tests -v
```

기본 데모와 팀 백엔드 선택 실행을 확인함.
팝업·트레이는 Windows에서도 확인하고 환경을 PR에 기록함.
실제 음성·개인 문서·키·모델 가중치·검색 인덱스는 커밋하지 않음.
개인 자료는 `.gitignore`에 등록한 `local_data/`, `recordings/`, `models/`, `indexes/`에 보관함.
배포 라이선스는 팀에서 결정한 후 추가함.
