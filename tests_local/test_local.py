"""팀 원본 이벤트와 UI 측 로컬 연결을 모델 없이 검증함."""

from copy import deepcopy
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "MeetingAssistant_v0_4_0"))
sys.path.insert(0, str(ROOT / "stt"))

from PySide6.QtCore import QProcess
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app import MeetingWindow
from local_integration.backend import IntegratedBackend
from local_integration.stt_adapter import STTAdapter
from stt_core.reconciler import Reconciler


def event(kind="partial", source="sherpa", uid=1, start=1000, end=2200, text="일정 변경", **extra):
    # 팀 전사 이벤트와 동일한 원본 필드를 구성함.
    data = dict(type=kind, source=source, utterance_id=uid, meeting_id="s1", speaker=None,
                start_ms=start, end_ms=end, text=text, confidence=None)
    data.update(extra)
    return data


class AdapterTest(unittest.TestCase):
    def setUp(self):
        # 테스트마다 독립적인 회의 어댑터를 준비함.
        self.adapter = STTAdapter("s1")

    def test_source_id_ms_and_optional_speaker(self):
        # 소스별 ID 충돌 방지와 ms→초 변환 및 null 화자를 검증함.
        draft = self.adapter.convert(event())["transcript"]
        final = self.adapter.convert(event("final", "whisper", supersedes=[1]))
        self.assertEqual(draft["id"], "sherpa:1")
        self.assertEqual(final["transcript"]["id"], "whisper:1")
        self.assertEqual(draft["start_seconds"], 1)
        self.assertEqual(draft["speaker"], "")
        self.assertEqual(final["remove"], ["sherpa:1"])

    def test_many_drafts_replaced_and_late_partial_suppressed(self):
        # 여러 초안과 늦은 partial이 정본과 함께 중복 표시되지 않음을 검증함.
        self.adapter.convert(event(uid=1, start=0, end=1000))
        self.adapter.convert(event(uid=2, start=1000, end=2000))
        final = self.adapter.convert(event("final", "whisper", start=0, end=2000, supersedes=[1, 2]))
        self.assertEqual(final["remove"], ["sherpa:1", "sherpa:2"])
        self.assertIsNone(self.adapter.convert(event(uid=2, start=1000, end=2000))["transcript"])

    def test_final_dedup_revision_unconfirmed_drop_and_old_session(self):
        # 중복 정본·수정 정본·미확정·삭제·이전 세션 필터를 검증함.
        raw = event("final", "whisper", supersedes=[])
        self.assertIsNotNone(self.adapter.convert(raw)["final"])
        self.assertIsNone(self.adapter.convert(raw)["final"])
        revision = deepcopy(raw)
        revision["text"] = "일정 확정을 보류합니다."
        self.assertTrue(self.adapter.convert(revision)["revised"])
        data = self.adapter.convert(event("unconfirmed", uid=3, start=3000, end=4000))["transcript"]
        self.assertFalse(data["is_final"])
        self.assertEqual(data["stt_state"], "unconfirmed")
        self.assertEqual(self.adapter.convert(event("drop", uid=3))["remove"], ["sherpa:3"])
        self.assertIsNone(self.adapter.convert(dict(raw, meeting_id="old"))["final"])

    def test_team_reconciler_output_is_consumed_without_changes(self):
        # 수정하지 않은 팀 Reconciler의 실제 출력이 UI 규격으로 변환됨을 검증함.
        outputs = []
        reconciler = Reconciler("s1", lambda raw: outputs.append(self.adapter.convert(raw)))
        reconciler.on_sherpa(event("draft"))
        reconciler.on_whisper(event("final", "whisper", text="확정 발언"))
        self.assertEqual(outputs[-1]["remove"], ["sherpa:1"])
        self.assertEqual(outputs[-1]["transcript"]["text"], "확정 발언")

    def test_bad_time_rejected(self):
        # 잘못된 시간 필드를 UI 전에 거부함.
        for start, end in [(True, 2000), (-1, 2000), (3000, 2000), (float("nan"), 2000)]:
            with self.assertRaises(ValueError):
                self.adapter.convert(event(start=start, end=end))


class LocalUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Qt 테스트 애플리케이션을 준비함.
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # 재생 프로세스를 사용하는 UI 통합 창을 준비함.
        self.backend = IntegratedBackend({"mode": "replay"})
        self.window = MeetingWindow(self.backend)

    def tearDown(self):
        # 각 테스트가 실행한 모든 하위 프로세스를 종료함.
        self.window.close()
        self.backend.shutdown()
        QTest.qWait(20)

    def wait_until(self, predicate, timeout=10000):
        # Qt 이벤트를 처리하며 명시한 완료 조건을 기다림.
        for _ in range(timeout // 20):
            QTest.qWait(20)
            if predicate():
                return
        self.fail("로컬 연결 완료 조건에 도달하지 못함.")

    def test_full_replay_subprocess_to_ui_and_rag_hook(self):
        # 프로세스→초안 교체→확정문 판단→후속 요청→종료의 전체 배선을 검증함.
        requests, errors = [], []
        self.backend.rag_requested.connect(requests.append)
        self.backend.error_occurred.connect(errors.append)
        self.window.start_meeting()
        self.wait_until(lambda: self.backend.state == "stopped")
        self.assertEqual(errors, [])
        self.assertEqual(set(self.window.transcripts), {"whisper:1", "whisper:2", "whisper:3", "sherpa:3"})
        self.assertEqual(len(self.backend.analysis_results), 3)
        self.assertEqual(len(requests), 3)
        self.assertEqual(self.window.cards, {})
        self.assertEqual(self.window.transcript_widgets["sherpa:3"].partial.text(), "미확정")
        self.assertIn("검증용 재생 결과", self.window.transcript_widgets["whisper:1"].analysis.text())
        self.assertIn("근거 검색", self.window.processing.text())
        positions = [self.window.transcript_layout.itemAt(i).widget().timestamp.text()
                     for i in range(len(self.window.transcripts))]
        self.assertEqual(positions, sorted(positions))

    def test_stop_cleans_processes_and_ignores_late_callbacks(self):
        # 명시적 종료 뒤 남은 프로세스와 지연 이벤트가 UI를 바꾸지 않음을 검증함.
        self.window.start_meeting()
        self.wait_until(lambda: self.backend.processes["stt"].state() == QProcess.ProcessState.Running)
        self.backend.stop()
        before = deepcopy(self.window.transcripts)
        self.backend.accept_stt(event("final", "whisper", meeting_id="late"))
        self.backend.shutdown()
        self.assertEqual(before, self.window.transcripts)
        self.assertTrue(all(p.state() == QProcess.ProcessState.NotRunning for p in self.backend.retired))

    def test_pause_resume_and_restart_session(self):
        # 재생 일시정지와 재개 및 새 회의의 독립 프로세스 실행을 검증함.
        self.window.start_meeting()
        first_session = self.window.session_id
        self.wait_until(lambda: bool(self.window.transcripts))
        self.backend.toggle_pause()
        QTest.qWait(300)
        count = len(self.window.transcripts)
        QTest.qWait(300)
        self.assertEqual(len(self.window.transcripts), count)
        self.assertEqual(self.backend.state, "paused")
        self.backend.toggle_pause()
        self.wait_until(lambda: self.backend.state == "stopped")
        self.window.begin_backend_session()
        self.assertNotEqual(self.window.session_id, first_session)
        self.wait_until(lambda: self.backend.state == "stopped")
        self.assertEqual(len(self.backend.analysis_results), 3)

    def test_file_pause_does_not_claim_unsupported_stt_action(self):
        # 팀 CLI가 지원하지 않는 파일 입력 일시정지를 UI에서도 성공으로 표시하지 않음.
        self.backend.config = {"mode": "live", "audio": "sample.wav"}
        self.backend.state = "running"
        errors = []
        self.backend.error_occurred.connect(errors.append)
        self.backend.toggle_pause()
        self.assertEqual(self.backend.state, "running")
        self.assertIn("지원하지 않습니다", errors[-1])

    def test_bad_live_model_configuration_is_reported(self):
        # 로컬 모델이 없으면 다운로드 없이 실행을 거부함을 검증함.
        self.backend.config = {"mode": "live"}
        errors = []
        self.backend.error_occurred.connect(errors.append)
        self.window.start_meeting()
        self.assertEqual(self.backend.state, "stopped")
        self.assertIn("whisper_model", errors[-1])
        self.assertEqual(self.backend.processes, {})

    def test_analysis_result_does_not_become_fake_evidence_card(self):
        # ANALYZE 결과를 문서 근거나 충돌 판정으로 변환하지 않음을 검증함.
        self.backend.prepare_session({"session_id": "s1", "title": "test", "documents": []})
        self.window.session_id = "s1"
        self.window.on_transcript({"session_id": "s1", "id": "whisper:1", "start_seconds": 1,
                                   "text": "확정문", "is_final": True})
        self.backend.accept_analysis({"type": "analysis", "session_id": "s1", "transcript": {"id": "whisper:1"},
                                      "judge": {"should_analyze": False, "utterance_type": "INFORMATION"},
                                      "embedding": {"vector": [1.0]}})
        self.assertEqual(self.window.cards, {})
        self.assertIn("후속 분석 생략", self.window.transcript_widgets["whisper:1"].analysis.text())


if __name__ == "__main__":
    unittest.main()
