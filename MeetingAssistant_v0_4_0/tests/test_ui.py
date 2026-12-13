"""신규/읽음, 초기 화면, 문서 추가와 최소화 팝업의 회귀 테스트."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from copy import deepcopy
import tempfile
import unittest
import json

from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint, QTimer

from app import MeetingWindow, SourceDialog
from backend import MockBackend
from documents import read_document
from theme import STYLESHEET


class MeetingUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 테스트에서 공유할 Qt 애플리케이션을 준비함.
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLESHEET)

    def setUp(self):
        # 각 테스트에 필요한 예시 데이터와 독립 창을 준비함.
        fixture = json.loads(Path(__file__).with_name('ui_fixture.json').read_text(encoding='utf-8'))
        self.window = MeetingWindow(backend=MockBackend(data=fixture))
        self.window.show()
        QTest.qWait(20)

    def tearDown(self):
        # 테스트 창을 종료하고 예약된 Qt 정리를 처리함.
        self.window.close()
        QTest.qWait(20)

    def start_demo(self):
        # 예시 문서로 회의를 시작하고 자동 타이머를 정지함.
        self.window.load_demo_documents()
        self.window.start_button.click()
        self.window.backend.timer.stop()
        QTest.qWait(20)

    def test_home_does_not_start_until_clicked(self):
        # 시작 버튼 전에는 전사가 실행되지 않음을 검증함.
        w = self.window
        self.assertIs(w.stack.currentWidget(), w.home_page)
        self.assertFalse(w.backend.timer.isActive())
        self.assertEqual(w.cards, {})
        w.meeting_name_input.setText('새 회의 테스트')
        self.start_demo()
        self.assertIs(w.stack.currentWidget(), w.meeting_root)
        self.assertEqual(w.meeting_title.text(), '새 회의 테스트')
        self.assertEqual(w.state, 'running')

    def test_start_without_documents_has_no_fake_sources(self):
        # 자료 없는 회의에 예시 근거 카드가 표시되지 않음을 검증함.
        w = self.window
        w.start_button.click()
        w.backend.timer.stop()
        self.assertEqual(len(w.transcripts), 3)
        self.assertEqual(w.cards, {})
        self.assertEqual(w.materials_button.text(), '참고 자료 0개')

    def test_unread_is_not_cleared_by_tab_or_auto_notification(self):
        # 탭 선택·자동 알림이 읽음 상태를 바꾸지 않음을 검증함.
        self.start_demo()
        w = self.window
        self.assertEqual(w.unread_cards, {'card-001'})
        self.assertTrue(w.pending_dot.isVisible())
        w.pending_tab.click()
        w.hide_toast()
        self.assertEqual(w.unread_cards, {'card-001'})
        w.card_widgets['card-001'].expand_button.click()
        self.assertFalse(w.pending_dot.isVisible())
        self.assertEqual(w.unread_cards, set())
        w.on_card(deepcopy(w.backend.data['cards'][0]))
        self.assertEqual(w.unread_cards, set())
        w.on_card(deepcopy(w.backend.data['cards'][1]))
        self.assertTrue(w.pending_dot.isVisible())
        w.read_all_button.click()
        self.assertFalse(w.pending_dot.isVisible())
        self.assertEqual(w.count_badge.text(), '2건')

    def test_defer_preserves_unread_until_opened_and_dismiss_clears_it(self):
        # 보류 이동 시 미확인을 유지하고 닫기 시 제거함을 검증함.
        self.start_demo()
        w = self.window
        w.card_widgets['card-001'].defer_button.click()
        self.assertFalse(w.pending_dot.isVisible())
        self.assertTrue(w.deferred_dot.isVisible())
        w.deferred_tab.click()
        self.assertIn('card-001', w.unread_cards)
        w.card_widgets['card-001'].expand_button.click()
        self.assertFalse(w.deferred_dot.isVisible())
        w.on_card(deepcopy(w.backend.data['cards'][1]))
        w.pending_tab.click()
        w.card_widgets['card-002'].dismiss()
        self.assertNotIn('card-002', w.unread_cards)

    def test_minimized_popup_is_independent_and_does_not_mark_read_on_show(self):
        # 최소화 팝업이 독립 표시되고 자동 읽음 처리되지 않음을 검증함.
        self.start_demo()
        w = self.window
        w.hide_toast()
        w.showMinimized()
        QTest.qWait(30)
        w.on_card(deepcopy(w.backend.data['cards'][1]))
        QTest.qWait(30)
        popup = w.desktop_popup
        self.assertTrue(w.isMinimized())
        self.assertTrue(popup.isVisible())
        self.assertIsNone(popup.parentWidget())
        self.assertTrue(popup.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        self.assertEqual(popup.visible_ids, ['card-001', 'card-002'])
        self.assertIn('card-002', w.unread_cards)
        QTest.mouseClick(popup.card_widgets['card-002'], Qt.MouseButton.LeftButton, pos=QPoint(60, 65))
        QTest.qWait(30)
        self.assertFalse(w.isMinimized())
        self.assertFalse(popup.isVisible())
        self.assertTrue(w.card_widgets['card-002'].expanded)

    def test_muted_notifications_still_receive_unread_cards(self):
        # 음소거 중에도 신규 카드를 수신함을 검증함.
        self.start_demo()
        w = self.window
        w.toggle_notifications()
        w.showMinimized()
        QTest.qWait(20)
        w.on_card(deepcopy(w.backend.data['cards'][1]))
        self.assertFalse(w.desktop_popup.isVisible())
        self.assertIn('card-002', w.unread_cards)
        self.assertEqual(w.count_badge.text(), '2건')

    def test_popup_shows_multiple_compact_cards_without_action_buttons(self):
        # 하단 버튼 없는 팝업 카드 여러 개가 표시됨을 검증함.
        self.start_demo()
        w = self.window
        w.hide_toast()
        w.showMinimized()
        w.show_toast('card-001')
        w.on_card(deepcopy(w.backend.data['cards'][1]))
        popup = w.desktop_popup
        self.assertEqual(popup.visible_ids, ['card-001', 'card-002'])
        self.assertLessEqual(popup.height(), w.screen().availableGeometry().height() - 36)
        first = popup.card_widgets['card-001']
        second = popup.card_widgets['card-002']
        self.assertLess(second.y(), first.y() + first.height())
        self.assertEqual(set(b.text() for b in first.findChildren(QPushButton)), {'×', first.source_button.text()})
        self.assertEqual(set(b.text() for b in second.findChildren(QPushButton)), {'×', second.source_button.text()})
        w.on_card(deepcopy(w.backend.data['cards'][1]))
        self.assertEqual(len(popup.card_widgets), 2)

    def test_popup_limits_visible_cards_and_keeps_overflow_in_main(self):
        # 팝업 표시 수 제한과 메인 카드 보존을 검증함.
        self.start_demo()
        w = self.window
        w.hide_toast()
        w.showMinimized()
        for index in range(2, 6):
            data = deepcopy(w.backend.data['cards'][0])
            data['id'] = f'card-{index:03d}'
            w.on_card(data)
        popup = w.desktop_popup
        self.assertEqual(popup.visible_ids, list(w.cards)[-len(popup.visible_ids):])
        self.assertLessEqual(len(popup.visible_ids), 3)
        self.assertIn(str(5 - len(popup.visible_ids)) + '건', popup.overflow.text())
        self.assertEqual(len(w.cards), 5)
        popup.card_widgets['card-005'].dismiss_button.click()
        self.assertNotIn('card-005', popup.visible_ids)
        self.assertIn('card-005', w.unread_cards)
        self.assertEqual(w.card_states['card-005'], 'pending')
        w.on_card(deepcopy(w.cards['card-005']))
        self.assertNotIn('card-005', popup.visible_ids)

    def test_popup_source_link_opens_the_matching_document_page(self):
        # 팝업 출처 링크가 정확한 원문 페이지를 여는지 검증함.
        self.start_demo()
        w = self.window
        w.hide_toast()
        w.showMinimized()
        w.show_toast('card-001')
        checked = []

        def accept_dialog():
            # 열린 원문 대화상자의 페이지를 검사하고 종료함.
            dialog = self.app.activeModalWidget()
            self.assertIsInstance(dialog, SourceDialog)
            self.assertEqual(dialog.page_select.currentIndex(), 2)
            checked.append(True)
            dialog.accept()

        QTimer.singleShot(30, accept_dialog)
        w.desktop_popup.card_widgets['card-001'].source_button.click()
        self.assertEqual(checked, [True])
        self.assertFalse(w.isMinimized())
        self.assertNotIn('card-001', w.unread_cards)

    def test_source_marks_only_the_clicked_card_read(self):
        # 원문 열기 시 선택한 카드만 읽음 처리됨을 검증함.
        self.start_demo()
        w = self.window
        duplicate = deepcopy(w.backend.data['cards'][0])
        duplicate['id'] = 'card-other'
        w.on_card(duplicate)
        original = w.show_source
        w.show_source = lambda document_id, page: None
        w.card_widgets['card-001'].source_button.click()
        w.show_source = original
        self.assertNotIn('card-001', w.unread_cards)
        self.assertIn('card-other', w.unread_cards)

    def test_popup_dismiss_and_new_session_reset(self):
        # 팝업 숨김과 새 회의 초기화 동작을 검증함.
        self.start_demo()
        w = self.window
        w.hide_toast()
        w.showMinimized()
        w.show_toast('card-001')
        w.desktop_popup.card_widgets['card-001'].dismiss_button.click()
        self.assertFalse(w.desktop_popup.isVisible())
        self.assertIn('card-001', w.unread_cards)
        self.assertEqual(w.card_states['card-001'], 'pending')
        w.restore_window()
        w.backend.start()
        w.backend.timer.stop()
        self.assertEqual(w.card_states['card-001'], 'pending')
        self.assertEqual(w.unread_cards, {'card-001'})

    def test_documents_import_deduplicates_and_source_viewer_works(self):
        # 문서 중복 등록 방지와 원문 표시를 검증함.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '자료.txt'
            path.write_text('문서 추가 테스트\n납품 기한은 12월 4일입니다.', encoding='utf-8')
            w = self.window
            w.import_documents([str(path), str(path)])
            for _ in range(100):
                QTest.qWait(10)
                if w.import_thread is None:
                    break
            self.assertIsNone(w.import_thread)
            self.assertTrue(w.start_button.isEnabled())
            self.assertEqual(len(w.prepared_documents), 1)
            w.start_button.click()
            w.backend.timer.stop()
            dialog = SourceDialog(w.documents, w.documents[0]['id'], parent=w)
            self.assertIn('납품 기한', dialog.content.toPlainText())
            self.assertEqual(dialog.page_select.currentText(), '1구역')
            dialog.close()

    def test_document_formats_and_bad_files(self):
        # 지원 문서 읽기와 잘못된 파일 거부를 검증함.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cp949 = root / '한국어.md'
            cp949.write_bytes('한글 문서입니다.'.encode('cp949'))
            self.assertEqual(read_document(cp949)['pages'], ['한글 문서입니다.'])
            empty = root / 'empty.txt'
            empty.write_text('  ')
            with self.assertRaises(ValueError):
                read_document(empty)
            from docx import Document
            doc = Document()
            doc.add_paragraph('DOCX 문서 읽기')
            doc.save(root / 'sample.docx')
            self.assertIn('DOCX 문서 읽기', read_document(root / 'sample.docx')['pages'][0])
            from pypdf import PdfWriter
            writer = PdfWriter()
            writer.add_blank_page(width=200, height=200)
            writer.write(root / 'scan.pdf')
            with self.assertRaises(ValueError):
                read_document(root / 'scan.pdf')

    def test_live_correction_pause_and_shutdown_still_work(self):
        # 발화 교정·일시정지·종료 동작을 검증함.
        self.start_demo()
        w = self.window
        for _ in range(7):
            w.backend.advance()
        self.assertTrue(w.transcripts['u-004']['is_final'])
        self.assertEqual(len(w.transcripts), 4)
        w.pause_button.click()
        elapsed = w.backend.elapsed
        w.backend.advance()
        self.assertEqual(w.backend.elapsed, elapsed)
        w.pause_button.click()
        w.backend.timer.stop()
        self.assertEqual(w.state, 'running')
        w.backend.stop()
        self.assertFalse(w.pause_button.isEnabled())
        self.assertFalse(w.desktop_popup.isVisible())


class ScenarioTimingTest(unittest.TestCase):
    def test_ninety_seconds_four_cards_and_final_hold(self):
        # 90초 데모의 카드 시각·최종 보류·재시작을 검증함.
        app = QApplication.instance() or QApplication([])
        backend = MockBackend()
        cards = []
        transcripts = {}
        backend.card_updated.connect(lambda data: cards.append((backend.step, data)))
        backend.transcript_updated.connect(lambda data: transcripts.update({data['id']: data}))
        backend.start()
        backend.timer.stop()
        self.assertEqual(backend.elapsed, 0)
        self.assertEqual(len(transcripts), 1)
        for _ in range(90):
            backend.advance()
        self.assertEqual([at for at, _ in cards], [22, 31, 47, 78])
        self.assertEqual(len({data['id'] for _, data in cards}), 4)
        self.assertEqual(len(transcripts), 11)
        self.assertTrue(transcripts['u-002']['is_final'])
        self.assertIn('결정', transcripts['u-007']['text'])
        self.assertIn('안 됩니다', transcripts['u-008']['text'])
        self.assertIn('보류', transcripts['u-010']['text'])
        self.assertEqual(cards[-1][1]['current_value'], '보류')
        self.assertEqual(backend.elapsed, 90)
        self.assertEqual(backend.state, 'stopped')
        backend.advance()
        self.assertEqual(backend.elapsed, 90)
        backend.start()
        backend.timer.stop()
        self.assertEqual(backend.elapsed, 0)
        self.assertEqual(backend.next_event, 1)


if __name__ == '__main__':
    unittest.main()
