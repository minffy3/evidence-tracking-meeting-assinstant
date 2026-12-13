"""UI와 전사/RAG 구현이 공유하는 Qt 인터페이스. 모델 실행 코드는 넣지 않는다."""

from copy import deepcopy

from PySide6.QtCore import QObject, Signal


class BackendBase(QObject):
    reset = Signal()
    transcript_updated = Signal(dict)
    transcript_removed = Signal(dict)
    analysis_updated = Signal(dict)
    card_updated = Signal(dict)
    state_changed = Signal(str)
    processing_changed = Signal(str)
    elapsed_changed = Signal(int)
    error_occurred = Signal(str)

    def __init__(self, parent=None):
        # 공통 회의 메타데이터와 세션 저장 공간을 초기화함.
        super().__init__(parent)
        self.data = {"meeting": {"title": "새 회의"}, "documents": []}
        self.session = None

    def prepare_session(self, session):
        # 회의 ID·제목·문서 입력을 독립 복사해 저장함.
        """start 전에 호출. session_id, title, documents를 독립 복사해 보관한다.

        문서 색인/모델 로딩은 여기서 동기 실행하지 말고 worker로 전달한다.
        documents[].pages는 페이지/구역별 원문이며 인덱스는 0부터 시작한다.
        카드의 page는 사용자가 보는 번호이므로 1부터 시작한다.
        """
        self.session = deepcopy(session)

    def start(self):
        # 회의 실행을 시작하는 인터페이스를 정의함.
        raise NotImplementedError("실제 백엔드의 start()를 구현하세요.")

    def toggle_pause(self):
        # 회의 일시정지와 재개를 제어하는 인터페이스를 정의함.
        raise NotImplementedError("실제 백엔드의 toggle_pause()를 구현하세요.")

    def stop(self):
        # 회의 실행을 종료하는 인터페이스를 정의함.
        raise NotImplementedError("실제 백엔드의 stop()을 구현하세요.")
