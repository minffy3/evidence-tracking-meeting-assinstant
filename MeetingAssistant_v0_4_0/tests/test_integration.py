"""실제 팀 코드 연결 시 문서 전달, 데이터 검증, 세션 분리를 검증함."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from copy import deepcopy
import json
import unittest

from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import QObject, QThread, Signal, Slot

from app import MeetingWindow, load_backend
from backend import MockBackend
from contracts import validate_card, validate_transcript
from examples.team_backend import TeamBackend


class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 테스트에서 공유할 Qt 애플리케이션을 준비함.
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # 각 테스트에 필요한 예시 데이터와 독립 창을 준비함.
        self.fixture = json.loads(Path(__file__).with_name("ui_fixture.json").read_text(encoding="utf-8"))
        self.window = MeetingWindow(MockBackend(data=self.fixture))

    def tearDown(self):
        # 테스트 창을 종료하고 예약된 Qt 정리를 처리함.
        self.window.close()
        QTest.qWait(10)

    def start(self):
        # 문서와 회의 이름을 준비해 연결 테스트를 시작함.
        self.window.load_demo_documents()
        self.window.meeting_name_input.setText("실제 연결 테스트")
        self.window.start_meeting()
        self.window.backend.timer.stop()

    def test_documents_title_and_session_reach_backend_as_snapshot(self):
        # 문서·회의 이름·ID가 독립 복사되어 백엔드에 전달됨을 검증함.
        self.start()
        session = self.window.backend.session
        self.assertEqual(session["title"], "실제 연결 테스트")
        self.assertEqual(session["session_id"], self.window.session_id)
        self.assertEqual(session["documents"], self.window.documents)
        self.window.documents[0]["pages"][0] = "변경"
        self.assertNotEqual(session["documents"][0]["pages"][0], "변경")

    def test_old_session_results_are_ignored(self):
        # 이전 회의의 전사·카드 결과가 무시됨을 검증함.
        self.start()
        data = deepcopy(self.fixture["transcripts"][0])
        data.update(id="stale", session_id="previous-session")
        self.window.on_transcript(data)
        self.assertNotIn("stale", self.window.transcripts)
        card = deepcopy(self.fixture["cards"][0])
        card.update(id="stale-card", session_id="previous-session")
        self.window.on_card(card)
        self.assertNotIn("stale-card", self.window.cards)

    def test_bad_payload_and_source_page_report_error_without_adding_items(self):
        # 잘못된 형식·문서·페이지 결과의 안전한 거부를 검증함.
        self.start()
        self.window.on_transcript({"id": "bad"})
        self.assertNotIn("bad", self.window.transcripts)
        self.assertIn("연결 확인 필요", self.window.processing.text())
        card = deepcopy(self.fixture["cards"][0])
        card.update(id="bad-page", page=9999)
        self.window.on_card(card)
        self.assertNotIn("bad-page", self.window.cards)
        self.assertIn("page", self.window.processing.text())
        card.update(id="bad-document", document_id="unknown")
        self.window.on_card(card)
        self.assertNotIn("bad-document", self.window.cards)

    def test_contract_rejects_invalid_types_and_nonfinite_times(self):
        # 시간·페이지의 잘못된 타입과 비유한 값을 거부함을 검증함.
        for value in (True, -1, float("inf"), float("nan"), "1"):
            data = deepcopy(self.fixture["transcripts"][0])
            data["start_seconds"] = value
            with self.assertRaises(ValueError):
                validate_transcript(data)
        for value in (True, 0, "3"):
            data = deepcopy(self.fixture["cards"][0])
            data["page"] = value
            with self.assertRaises(ValueError):
                validate_card(data)

    def test_example_routes_only_final_transcripts_and_stops_late_results(self):
        # 확정 발화 전달과 정지·이전 회의 결과 차단을 검증함.
        backend = load_backend("examples.team_backend:create_backend")
        self.assertIsInstance(backend, TeamBackend)
        backend.prepare_session({"session_id": "s1", "title": "테스트", "documents": []})
        seen, finals, errors = [], [], []
        backend.transcript_updated.connect(seen.append)
        backend.final_transcript_ready.connect(finals.append)
        backend.error_occurred.connect(errors.append)
        backend.start()
        backend.timer.stop()
        data = deepcopy(self.fixture["transcripts"][0])
        data.update(session_id="s1", is_final=False)
        backend.receive_transcript(data)
        self.assertEqual(len(seen), 1)
        self.assertEqual(finals, [])
        data["is_final"] = True
        backend.receive_transcript(data)
        self.assertEqual(len(finals), 1)
        backend.toggle_pause()
        backend.receive_transcript(data)
        self.assertEqual(len(seen), 2)
        backend.toggle_pause()
        backend.stop()
        backend.receive_transcript(data)
        self.assertEqual(len(seen), 2)
        backend.start()
        backend.timer.stop()
        data.pop("session_id")
        backend.receive_transcript(data)
        self.assertEqual(len(errors), 1)
        backend.stop()

    def test_team_backend_displays_real_format_events_in_window(self):
        # 팀 백엔드의 전사·카드 Signal이 실제 화면과 출처에 연결됨을 검증함.
        self.window.close()
        backend = TeamBackend()
        self.window = MeetingWindow(backend)
        self.window.prepared_documents = deepcopy(self.fixture["documents"])
        self.window.start_meeting()
        backend.timer.stop()
        session_id = self.window.session_id
        transcript = deepcopy(self.fixture["transcripts"][0])
        transcript["session_id"] = session_id
        backend.receive_transcript(transcript)
        card = deepcopy(self.fixture["cards"][0])
        card.update(session_id=session_id, utterance_id=transcript["id"])
        backend.receive_card(card)
        self.assertEqual(len(self.window.transcripts), 1)
        self.assertEqual(len(self.window.cards), 1)
        self.assertIn(card["id"], self.window.unread_cards)
        self.assertEqual(self.window.card_widgets[card["id"]].data["document_id"], card["document_id"])

    def test_background_worker_signal_updates_ui_on_gui_thread(self):
        # 별도 worker의 결과가 Qt Signal을 통해 화면에 반영됨을 검증함.
        self.start()
        data = deepcopy(self.fixture["transcripts"][0])
        data.update(id="thread-result", session_id=self.window.session_id)

        class Worker(QObject):
            ready = Signal(dict)
            finished = Signal()

            @Slot()
            def run(self):
                # 별도 스레드에서 전사 결과와 작업 완료 Signal을 전달함.
                self.ready.emit(deepcopy(data))
                self.finished.emit()

        thread = QThread()
        worker = Worker()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.ready.connect(self.window.on_transcript)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.start()
        try:
            for _ in range(100):
                QTest.qWait(10)
                if "thread-result" in self.window.transcripts:
                    break
            self.assertIn("thread-result", self.window.transcripts)
        finally:
            thread.quit()
            thread.wait()


if __name__ == "__main__":
    unittest.main()
