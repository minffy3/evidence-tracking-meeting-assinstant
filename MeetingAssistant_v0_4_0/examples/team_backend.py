"""모델 없이 실행 가능한 팀 연결 골격. 실제 전사/RAG 기능은 제공하지 않는다.

실행: python app.py --backend examples.team_backend:create_backend
worker의 결과 Signal을 receive_transcript/receive_card에 연결한다.
오디오 입력과 worker 시작/취소는 팀 통합 담당자가 추가해야 한다.
"""

from copy import deepcopy

from PySide6.QtCore import QTimer, Signal, Slot

from backend_base import BackendBase
from contracts import validate_card, validate_transcript


class TeamBackend(BackendBase):
    # worker가 각각 문서 색인과 확정 발화 처리를 시작할 때 받는 입력.
    session_prepared = Signal(dict)
    final_transcript_ready = Signal(dict)
    pause_requested = Signal(bool)
    stop_requested = Signal(str)

    def __init__(self, parent=None):
        # 팀 연결 예제의 실행 상태와 경과 시간 타이머를 초기화함.
        super().__init__(parent)
        self.state = "stopped"
        self.elapsed = 0
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)

    def prepare_session(self, session):
        # 기존 실행을 종료한 뒤 새 회의 입력을 독립 복사해 저장함.
        if self.state != "stopped":
            self.stop()
        super().prepare_session(session)

    @Slot()
    def start(self):
        # 화면을 초기화하고 회의 시작 상태와 문서 입력을 전달함.
        if self.session is None:
            self.error_occurred.emit("회의 정보를 먼저 prepare_session()으로 전달하세요.")
            return
        self.timer.stop()
        self.elapsed = 0
        self.reset.emit()
        self.state = "running"
        self.state_changed.emit(self.state)
        self.elapsed_changed.emit(0)
        self.processing_changed.emit("팀 백엔드 예제 · 전사/RAG worker 연결 대기")
        self.timer.start()
        # 여기에서 worker에 문서/회의 정보를 보낸다. 색인 완료 여부는 worker가 관리한다.
        self.session_prepared.emit(deepcopy(self.session))

    @Slot()
    def toggle_pause(self):
        # 시간 진행을 제어하고 worker에 일시정지·재개를 요청함.
        if self.state == "stopped":
            return
        paused = self.state == "running"
        self.state = "paused" if paused else "running"
        self.timer.stop() if paused else self.timer.start()
        self.pause_requested.emit(paused)
        self.state_changed.emit(self.state)
        self.processing_changed.emit("일시정지" if paused else "전사/RAG 결과 대기")

    @Slot()
    def stop(self):
        # 시간 진행을 종료하고 worker에 해당 회의 취소를 요청함.
        was_active = self.state != "stopped"
        self.timer.stop()
        self.state = "stopped"
        self.state_changed.emit(self.state)
        if was_active and self.session:
            self.stop_requested.emit(self.session["session_id"])
        self.processing_changed.emit("회의가 종료됐어요")

    @Slot()
    def tick(self):
        # 실행 중인 회의의 경과 시간을 1초씩 갱신함.
        if self.state == "running":
            self.elapsed += 1
            self.elapsed_changed.emit(self.elapsed)

    def accepts(self, data, validator):
        # 현재 실행 상태·회의 ID·입력 규격에 맞는 worker 결과만 허용함.
        try:
            validator(data)
        except ValueError as error:
            self.error_occurred.emit(str(error))
            return False
        if not data.get("session_id"):
            self.error_occurred.emit("실제 worker 결과에는 session_id가 필요합니다.")
            return False
        return (self.state == "running" and self.session is not None
                and data["session_id"] == self.session["session_id"])

    @Slot(dict)
    def receive_transcript(self, data):
        # worker 전사를 UI에 전달하고 확정 발화만 후속 처리로 전달함.
        if self.accepts(data, validate_transcript):
            self.transcript_updated.emit(deepcopy(data))
            if data["is_final"]:
                self.final_transcript_ready.emit(deepcopy(data))

    @Slot(dict)
    def receive_card(self, data):
        # worker 카드 결과를 검사하고 UI에 전달함.
        if self.accepts(data, validate_card):
            self.card_updated.emit(deepcopy(data))


def create_backend():
    # 실제 worker 연결을 위한 팀 백엔드 예제 인스턴스를 생성함.
    return TeamBackend()
