"""JSON 시간표에 따라 전사와 RAG 결과를 보내는 UI용 데모 공급기."""

from copy import deepcopy
from pathlib import Path
import json

from PySide6.QtCore import QTimer, Slot, Qt

from backend_base import BackendBase


class MockBackend(BackendBase):
    def __init__(self, parent=None, data=None):
        # 예시 JSON·이벤트 순서·1초 타이머를 초기화함.
        super().__init__(parent)
        if data is None:
            path = Path(__file__).with_name("demo_data.json")
            data = json.loads(path.read_text(encoding="utf-8"))
        self.data = deepcopy(data)
        self.events = sorted(self.data["events"], key=lambda event: event["at"])
        self.state = "stopped"
        self.elapsed = self.data["meeting"]["initial_elapsed"]
        self.step = 0
        self.next_event = 0
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.advance)

    @Slot()
    def start(self):
        # 데모 상태를 초기화하고 첫 이벤트와 타이머를 시작함.
        self.timer.stop()
        self.step = 0
        self.next_event = 0
        self.elapsed = self.data["meeting"]["initial_elapsed"]
        self.reset.emit()
        self.state = "running"
        self.state_changed.emit(self.state)
        self.elapsed_changed.emit(self.elapsed)
        self.processing_changed.emit("음성을 듣고 있어요")
        self.emit_due_events()
        self.timer.start()

    @Slot()
    def toggle_pause(self):
        # 데모 이벤트와 경과 시간의 일시정지·재개를 처리함.
        if self.state == "stopped":
            return
        if self.state == "running":
            self.state = "paused"
            self.timer.stop()
            self.processing_changed.emit("전사가 일시정지됐어요")
        else:
            self.state = "running"
            self.timer.start()
            self.processing_changed.emit("음성을 듣고 있어요")
        self.state_changed.emit(self.state)

    @Slot()
    def stop(self):
        # 데모 타이머를 멈추고 종료 상태를 전달함.
        self.timer.stop()
        self.state = "stopped"
        self.state_changed.emit(self.state)
        self.processing_changed.emit("회의가 종료됐어요")

    def emit_due_events(self):
        # 현재 시각까지 도착한 예시 전사·카드·처리 상태를 전달함.
        while self.next_event < len(self.events) and self.events[self.next_event]["at"] <= self.step:
            event = self.events[self.next_event]
            self.next_event += 1
            if event["type"] == "transcript":
                self.transcript_updated.emit(deepcopy(self.data["transcripts"][event["index"]]))
            elif event["type"] == "card":
                card = self.data["cards"][event["index"]]
                # 준비한 자료가 없는 데모에서는 해당 예시 근거를 발행하지 않음.
                if self.session is not None and not any(
                        doc["id"] == card["document_id"] for doc in self.session["documents"]):
                    continue
                self.card_updated.emit(deepcopy(card))
            else:
                self.processing_changed.emit(event["text"])

    @Slot()
    def advance(self):
        # 데모 시간을 1초 진행하고 예정 이벤트와 자동 종료를 처리함.
        if self.state != "running":
            return
        self.elapsed += 1
        self.step += 1
        self.elapsed_changed.emit(self.elapsed)
        self.emit_due_events()
        if self.step >= self.data["meeting"]["duration_seconds"]:
            self.stop()
            self.processing_changed.emit(self.data["meeting"].get("completion_text", "시연이 끝났어요"))
