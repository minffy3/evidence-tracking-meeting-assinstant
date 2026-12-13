"""실시간 전사와 근거 카드 UI. 실행은 python app.py."""

import sys
import argparse
import importlib
import logging
from uuid import uuid4

from copy import deepcopy

from PySide6.QtCore import QEvent, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QFont, QFontDatabase, QIcon, QPainter, QPixmap, QColor
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout,
    QLabel, QListWidget, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QSplitter, QVBoxLayout, QWidget, QStackedWidget,
    QLineEdit, QFileDialog, QMenu, QSystemTrayIcon, QLayout,
)

from backend import MockBackend
from contracts import validate_transcript, validate_card
from documents import DocumentImportThread
from theme import STYLESHEET

APP_VERSION = "0.5.0"


def label(text, name="", wrap=False):
    # 텍스트 형식과 줄바꿈 옵션을 적용한 공통 라벨을 생성함.
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def button(text, callback, name="", tooltip=""):
    # 공통 버튼을 생성하고 클릭 동작과 도구 설명을 연결함.
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(callback)
    widget.setToolTip(tooltip)
    return widget


def time_text(seconds):
    # 경과 초를 시·분·초 표시 문자열로 변환함.
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def clear_layout(layout):
    # 레이아웃에 등록된 위젯을 제거하고 삭제를 예약함.
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


class TranscriptItem(QFrame):
    def __init__(self, data, parent=None):
        # 전사문·화자·시간·교정 상태를 표시할 위젯을 초기화함.
        super().__init__(parent)
        self.setObjectName("Speech")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 22)
        layout.setSpacing(14)
        meta = QHBoxLayout()
        self.latest_badge = label("최신 발언", "Latest")
        meta.addWidget(self.latest_badge)
        self.timestamp = label("", "SpeechTime")
        meta.addWidget(self.timestamp)
        meta.addStretch()
        self.partial = label("교정 중", "Partial")
        meta.addWidget(self.partial)
        layout.addLayout(meta)
        self.text = label("", "SpeechText", True)
        layout.addWidget(self.text)
        self.analysis = label("", "Muted", True)
        self.analysis.hide()
        layout.addWidget(self.analysis)
        self.update_data(data)

    def update_data(self, data):
        # 같은 발화 ID의 텍스트·화자·확정 여부를 갱신함.
        speaker = data.get("speaker", "")
        suffix = f" · {speaker}" if speaker else ""
        self.timestamp.setText(time_text(data["start_seconds"]) + suffix)
        self.text.setText(data["text"])
        self.partial.setText("미확정" if data.get("stt_state") == "unconfirmed" else "교정 중")
        self.partial.setVisible(not data["is_final"])
        self.analysis.setText(data.get("analysis_text", ""))
        self.analysis.setVisible(bool(data.get("analysis_text")))

    def set_latest(self, latest):
        # 최신 발언 강조 상태를 바꾸고 하위 위젯 스타일을 갱신함.
        self.setProperty("latest", latest)
        self.latest_badge.setVisible(latest)
        # 상태가 바뀌면 자식 글자에도 최신 발언 스타일을 다시 적용한다.
        for widget in (self, self.text, self.timestamp):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.updateGeometry()


class EvidenceCard(QFrame):
    status_requested = Signal(str, str)
    expansion_changed = Signal(str, bool)
    source_requested = Signal(str, int)
    utterance_requested = Signal(str)

    def __init__(self, data, transcript, document_name, deferred=False,
                 expanded=False, unread=False, parent=None, show_actions=True):
        # 비교 값·근거·출처·사용자 동작을 포함한 카드를 구성함.
        super().__init__(parent)
        self.data = data
        self.setObjectName("EvidenceCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        meta = QHBoxLayout()
        meta.addWidget(label("확인 필요", "Flag"))
        meta.addWidget(label(data["topic"], "Muted"))
        self.unread_badge = label("신규", "UnreadBadge")
        self.unread_badge.setVisible(unread)
        meta.addWidget(self.unread_badge)
        meta.addStretch()
        layout.addLayout(meta)
        layout.addWidget(label(data["question"], "Question", True))
        layout.addWidget(label(data["reason"], "Muted", True))

        comparison = QFrame()
        comparison.setObjectName("Comparison")
        compare_layout = QHBoxLayout(comparison)
        compare_layout.setContentsMargins(14, 14, 14, 14)
        compare_layout.setSpacing(8)
        for column, (caption, value, object_name) in enumerate((
            (data["existing_label"], data["existing_value"], "Date"),
            (data["current_label"], data["current_value"], "NewDate"),
        )):
            if column:
                compare_layout.addWidget(label("→"))
            cell = QVBoxLayout()
            cell.setSpacing(5)
            cell.addWidget(label(caption, "Muted", True))
            cell.addWidget(label(value, object_name, True))
            compare_layout.addLayout(cell, 1)
        layout.addWidget(comparison)

        self.source_button = button(
            f"{document_name} · {data['page']}쪽 ↗", self.open_source, "Link"
        )
        layout.addWidget(self.source_button)
        self.details = None
        self.expand_button = None
        if show_actions:
            self.details = QWidget()
            details_layout = QVBoxLayout(self.details)
            details_layout.setContentsMargins(0, 0, 0, 0)
            details_layout.setSpacing(9)
            details_layout.addWidget(label("등록된 근거", "Muted"))
            details_layout.addWidget(label(f"“{data['quote']}”", wrap=True))
            details_layout.addSpacing(5)
            details_layout.addWidget(label("현재 발언", "Muted"))
            spoken = transcript.get("text", "연결된 발언을 기다리고 있어요.")
            details_layout.addWidget(label(f"“{spoken}”", wrap=True))
            details_layout.addWidget(button(
                "연결된 발언으로 이동", self.open_utterance, "Link"
            ))
            layout.addWidget(self.details)
    
            actions = QHBoxLayout()
            actions.setSpacing(8)
            self.expand_button = button("근거 보기", self.toggle_details, "Primary")
            actions.addWidget(self.expand_button)
            self.defer_button = button(
                "확인 대기로" if deferred else "나중에 확인", self.defer
            )
            actions.addWidget(self.defer_button)
            actions.addWidget(button("닫기", self.dismiss))
            layout.addLayout(actions)
        self.deferred = deferred
        self.set_expanded(expanded)

    def set_unread(self, unread):
        # 카드의 신규 표시를 읽음 여부에 맞게 갱신함.
        self.unread_badge.setVisible(unread)

    def set_expanded(self, expanded):
        # 근거 상세 영역과 펼치기 버튼의 표시 상태를 갱신함.
        if self.details is not None:
            self.details.setVisible(expanded)
            self.expand_button.setText("근거 접기" if expanded else "근거 보기")
        self.expanded = expanded

    def toggle_details(self):
        # 카드의 근거 상세 영역을 접거나 펼치고 변경을 전달함.
        self.set_expanded(not self.expanded)
        self.expansion_changed.emit(self.data["id"], self.expanded)

    def open_source(self):
        # 카드에 연결된 문서 ID와 페이지 열기를 요청함.
        self.source_requested.emit(self.data["document_id"], self.data["page"])

    def open_utterance(self):
        # 카드에 연결된 발화로 이동하도록 발화 ID를 전달함.
        self.utterance_requested.emit(self.data["utterance_id"])

    def defer(self):
        # 카드를 나중에 확인 또는 확인 대기 상태로 이동하도록 요청함.
        status = "pending" if self.deferred else "deferred"
        self.status_requested.emit(self.data["id"], status)

    def dismiss(self):
        # 메인 카드의 닫기 상태 변경을 요청함.
        self.status_requested.emit(self.data["id"], "dismissed")


class SourceDialog(QDialog):
    """데모 자료를 페이지별로 보여준다. 실제 문서 연결 시 교체할 뷰어."""

    def __init__(self, documents, document_id=None, page=1, parent=None):
        # 문서 선택·페이지 이동·원문 표시 대화상자를 초기화함.
        super().__init__(parent)
        self.documents = documents
        self.setWindowTitle("참고 자료")
        self.resize(850, 560)
        layout = QVBoxLayout(self)
        layout.addWidget(label("참고 자료", "Heading"))
        layout.addWidget(label("PDF는 페이지별로, TXT·MD·DOCX는 텍스트 구역으로 보여줘요.", "Muted"))
        split = QSplitter()
        self.list = QListWidget()
        self.list.addItems([doc["name"] for doc in documents])
        split.addWidget(self.list)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(12, 0, 0, 0)
        self.page_select = QComboBox()
        right_layout.addWidget(self.page_select)
        self.content = QPlainTextEdit()
        self.content.setReadOnly(True)
        right_layout.addWidget(self.content, 1)
        split.addWidget(right)
        split.setSizes([250, 550])
        layout.addWidget(split, 1)
        close = button("닫기", self.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        self.list.currentRowChanged.connect(self.select_document)
        self.page_select.currentIndexChanged.connect(self.select_page)
        index = next((i for i, doc in enumerate(documents)
                      if doc["id"] == document_id), 0)
        self.list.setCurrentRow(index)
        self.page_select.setCurrentIndex(max(0, min(page - 1, self.page_select.count() - 1)))

    def select_document(self, index):
        # 선택한 문서의 페이지 목록을 구성하고 원문을 표시함.
        if index < 0:
            return
        self.page_select.blockSignals(True)
        self.page_select.clear()
        doc = self.documents[index]
        unit = doc.get("page_label", "쪽")
        self.page_select.addItems([f"{i + 1}{unit}" for i in range(len(doc["pages"]))])
        self.page_select.blockSignals(False)
        self.select_page(0)

    def select_page(self, page):
        # 선택한 페이지 또는 텍스트 구역의 원문을 표시함.
        index = self.list.currentRow()
        if index >= 0 and page >= 0:
            self.content.setPlainText(self.documents[index]["pages"][page])


class CompactNotificationCard(EvidenceCard):
    """메인 근거 카드의 같은 내용을 사용하고 하단 동작 버튼만 생략한다."""

    opened = Signal(str)
    dismissed = Signal(str)

    def __init__(self, data, document_name, parent=None):
        # 하단 동작 버튼 없는 팝업 카드와 닫기 동작을 구성함.
        super().__init__(data, {}, document_name, parent=parent, show_actions=False)
        self.card_id = data["id"]
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(data["question"] + " · 클릭하면 상세 카드 열기")
        self.layout().setContentsMargins(22, 22, 22, 16)
        self.dismiss_button = button("×", self.dismiss, "ReferenceDismiss", "이 팝업만 닫기")
        self.dismiss_button.setFixedSize(24, 24)
        self.layout().itemAt(0).layout().addWidget(self.dismiss_button)
        for child in self.findChildren(QLabel):
            child.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def dismiss(self):
        # 팝업 카드 숨김 요청을 전달함.
        self.dismissed.emit(self.card_id)

    def mouseReleaseEvent(self, event):
        # 왼쪽 클릭 시 팝업 카드 열기 요청을 전달함.
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.opened.emit(self.card_id)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        # Enter·Space 입력 시 팝업 카드 열기 요청을 전달함.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.card_id)
            event.accept()
            return
        super().keyPressEvent(event)


class DesktopCardPopup(QFrame):
    """가벼운 알림 카드를 최대 세 장까지 겹쳐 놓는 독립 창."""

    def __init__(self, owner):
        # 메인 창과 독립적인 최상위 카드 팝업을 초기화함.
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.FramelessWindowHint)
        self.owner = owner
        self.setObjectName("PopupDeck")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.card_widgets = {}
        self.visible_ids = []
        self.hidden_ids = set()
        self.overflow = label("", "PopupOverflow")
        self.overflow.setParent(self)
        self.overflow.hide()

    def present(self):
        # 미확인 카드를 화면 공간에 맞게 구성하고 독립 팝업으로 표시함.
        available = [key for key in self.owner.cards
                     if self.owner.card_states[key] == "pending"
                     and key in self.owner.unread_cards and key not in self.hidden_ids]
        if not available:
            self.hide()
            self.visible_ids = []
            return
        area = (self.owner.screen() or QApplication.primaryScreen()).availableGeometry()
        # 이미지의 카드 비율에 맞추고, 겹치는 부분은 아래 여백만 사용한다.
        overlap, inset = 10, 8
        for widget in self.card_widgets.values():
            widget.hide()
            widget.deleteLater()
        self.card_widgets.clear()
        card_width = min(540, area.width() - 48)
        candidates = []
        for key in available[-3:]:
            data = self.owner.cards[key]
            document = next(doc for doc in self.owner.documents if doc["id"] == data["document_id"])
            card = CompactNotificationCard(data, document["name"], self)
            card.resize(card_width, 326)
            card.layout().activate()
            height = max(326, card.layout().heightForWidth(card_width))
            card.opened.connect(self.owner.open_card)
            card.dismissed.connect(self.dismiss_card)
            card.source_requested.connect(
                lambda document_id, page, card_id=key: self.open_source(card_id, document_id, page)
            )
            candidates.append((key, card, height))
        while len(candidates) > 1 and sum(item[2] for item in candidates) - overlap * (len(candidates) - 1) + 32 > area.height() - 36:
            _, removed, _ = candidates.pop(0)
            removed.deleteLater()
        self.visible_ids = [item[0] for item in candidates]
        remaining = len(available) - len(candidates)
        y = 32 if remaining else 0
        self.overflow.setText(f"이외 {remaining}건은 회의 창에서 확인")
        self.overflow.setVisible(remaining > 0)
        self.overflow.setGeometry(8, 0, 480, 28)
        for index, (key, card, height) in enumerate(candidates):
            x = (len(candidates) - index - 1) * inset
            card.setGeometry(x, y, card_width, height)
            card.show()
            card.raise_()
            self.card_widgets[key] = card
            y += height - overlap
        width = card_width + inset * (len(candidates) - 1)
        self.setFixedSize(width, y + overlap)
        self.move(area.right() - width - 18, area.bottom() - self.height() - 18)
        self.show()

    def open_source(self, card_id, document_id, page):
        # 카드를 메인 창에서 열고 연결된 원문 페이지를 표시함.
        self.owner.open_card(card_id)
        self.owner.show_source(document_id, page)

    def dismiss_card(self, card_id):
        # 팝업만 숨긴다. 메인 카드와 미확인 표시는 그대로 남긴다.
        # 선택한 팝업만 숨기고 남은 팝업 목록을 다시 구성함.
        self.hidden_ids.add(card_id)
        self.present()

    def reset(self):
        # 팝업의 숨김 기록과 표시 위젯을 초기화함.
        self.hide()
        self.hidden_ids.clear()
        self.visible_ids = []

    def closeEvent(self, event):
        # 팝업 닫기를 위젯 숨김 동작으로 처리함.
        event.ignore()
        self.hidden_ids.update(self.visible_ids)
        self.hide()


class MeetingWindow(QMainWindow):
    def __init__(self, backend=None):
        # 회의 상태·초기 화면·팝업을 준비하고 백엔드 Signal을 연결함.
        super().__init__()
        self.closing = False
        self.session_id = None
        self.backend = backend or MockBackend(self)
        self.ui_info = deepcopy(self.backend.data.get("ui", {}))
        self.transcripts = {}
        self.transcript_widgets = {}
        self.cards = {}
        self.card_states = {}
        self.expanded_cards = set()
        self.unread_cards = set()
        self.card_widgets = {}
        self.active_tab = "pending"
        self.notifications_muted = False
        self.toast_card_id = None
        self.state = "stopped"
        self.demo_documents = deepcopy(self.backend.data["documents"])
        self.prepared_documents = []
        self.documents = []
        self.import_thread = None
        self.setWindowTitle(f"회의 도우미 v{APP_VERSION} · 전사와 근거 확인")
        self.resize(1320, 860)
        self.setMinimumSize(1040, 680)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.build_ui()
        self.build_home()
        self.stack.setCurrentWidget(self.home_page)
        self.desktop_popup = DesktopCardPopup(self)
        self.setup_tray()
        self.backend.reset.connect(self.reset_view)
        self.backend.transcript_updated.connect(self.on_transcript)
        self.backend.transcript_removed.connect(self.on_transcript_removed)
        self.backend.analysis_updated.connect(self.on_analysis)
        self.backend.card_updated.connect(self.on_card)
        self.backend.state_changed.connect(self.on_state)
        self.backend.processing_changed.connect(self.processing.setText)
        self.backend.elapsed_changed.connect(self.on_elapsed)
        self.backend.error_occurred.connect(self.on_backend_error)
        if hasattr(self.backend, "answer_ready"):
            self.backend.answer_ready.connect(self.show_answer)
            self.backend.cards_invalidated.connect(self.invalidate_cards)

    def build_home(self):
        # 회의 이름·문서 목록·시작 버튼이 있는 초기 화면을 구성함.
        self.home_page = QScrollArea()
        self.home_page.setWidgetResizable(True)
        home_content = QWidget()
        home_content.setObjectName("AppRoot")
        outer = QVBoxLayout(home_content)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        outer.setContentsMargins(56, 32, 56, 32)
        outer.setSpacing(18)
        outer.addWidget(label(f"회의 도우미 · v{APP_VERSION}", "Heading"))
        outer.addWidget(label("회의를 시작할 준비가 됐나요?", "HomeTitle", True))
        outer.addWidget(label(self.ui_info.get("home_hint", "문서를 준비하고 회의를 시작하세요. 최소화해도 새 근거를 확인할 수 있어요."), "Muted", True))
        outer.addWidget(label("회의 이름"))
        self.meeting_name_input = QLineEdit(self.backend.data["meeting"]["title"])
        self.meeting_name_input.setMaxLength(100)
        self.meeting_name_input.setPlaceholderText("회의 이름을 입력하세요")
        outer.addWidget(self.meeting_name_input)
        documents_header = QHBoxLayout()
        self.home_doc_count = label("참고 문서 0개", "Heading")
        documents_header.addWidget(self.home_doc_count)
        documents_header.addStretch()
        self.add_document_button = button("문서 넣기", self.choose_documents)
        documents_header.addWidget(self.add_document_button)
        self.demo_document_button = button("예시 문서 불러오기", self.load_demo_documents)
        self.demo_document_button.setVisible(bool(self.demo_documents))
        documents_header.addWidget(self.demo_document_button)
        outer.addLayout(documents_header)
        self.document_list = QListWidget()
        self.document_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.document_list.itemDoubleClicked.connect(self.preview_home_document)
        self.document_list.setMinimumHeight(160)
        outer.addWidget(self.document_list, 1)
        document_actions = QHBoxLayout()
        document_actions.addWidget(label("TXT · MD · PDF · DOCX / 더블클릭하면 원문 보기", "Muted"))
        document_actions.addStretch()
        self.remove_document_button = button("선택 문서 빼기", self.remove_documents, "Small")
        document_actions.addWidget(self.remove_document_button)
        outer.addLayout(document_actions)
        self.home_status = label("문서 없이 전사 화면부터 시작해도 괜찮아요.", "Muted", True)
        outer.addWidget(self.home_status)
        outer.addWidget(label(self.ui_info.get("home_notice", "현재는 UI 데모예요. 가져온 문서는 원문 보기용이며 전사·검색 결과는 가상 데이터입니다."), "DemoNotice", True))
        self.start_button = button("회의 시작", self.start_meeting, "Primary")
        if getattr(self.backend, "config", {}).get("mode") == "qa":
            self.start_button.setText("문서 질의응답 시작")
        self.start_button.setMinimumHeight(54)
        outer.addWidget(self.start_button)
        self.home_page.setWidget(home_content)
        self.stack.insertWidget(0, self.home_page)

    def refresh_home_documents(self):
        # 준비 중인 문서 목록과 개수 안내를 갱신함.
        self.document_list.clear()
        for doc in self.prepared_documents:
            kind = "예시" if doc.get("is_demo") else "가져온 문서"
            self.document_list.addItem(f"{doc['name']}    ·    {kind}")
        self.home_doc_count.setText(f"참고 문서 {len(self.prepared_documents)}개")

    def load_demo_documents(self):
        # 중복을 제외한 예시 문서를 준비 목록에 추가함.
        known = {doc["id"] for doc in self.prepared_documents}
        for doc in self.demo_documents:
            if doc["id"] not in known:
                self.prepared_documents.append(dict(deepcopy(doc), is_demo=True))
        self.refresh_home_documents()
        self.home_status.setText("예시 문서로 근거 카드와 팝업 동작을 확인할 수 있어요.")

    def choose_documents(self):
        # 파일 선택 창에서 가져올 문서 경로를 선택함.
        filenames, _ = QFileDialog.getOpenFileNames(
            self, "참고 문서 넣기", "", "문서 (*.txt *.md *.pdf *.docx)"
        )
        if filenames:
            self.import_documents(filenames)

    def import_documents(self, filenames):
        # 별도 스레드에서 선택 문서의 텍스트 추출을 시작함.
        if self.import_thread is not None:
            return
        self.set_import_busy(True)
        self.home_status.setText("문서 내용을 읽고 있어요…")
        self.import_thread = DocumentImportThread(filenames, self)
        self.import_thread.loaded.connect(self.documents_loaded)
        self.import_thread.finished.connect(self.import_finished)
        self.import_thread.start()

    def set_import_busy(self, busy):
        # 문서를 읽는 동안 문서 조작과 회의 시작 버튼을 제어함.
        for widget in (self.add_document_button, self.start_button,
                       self.demo_document_button, self.remove_document_button):
            widget.setEnabled(not busy)

    @Slot(list, list)
    def documents_loaded(self, documents, errors):
        # 읽은 문서를 중복 없이 등록하고 읽기 오류를 안내함.
        if self.closing:
            return
        known = {doc["id"] for doc in self.prepared_documents}
        added = 0
        for doc in documents:
            if doc["id"] not in known:
                self.prepared_documents.append(doc)
                known.add(doc["id"])
                added += 1
        self.refresh_home_documents()
        self.home_status.setText(f"문서 {added}개 추가 · 읽지 못한 파일 {len(errors)}개")
        if errors:
            QMessageBox.warning(self, "일부 문서를 읽지 못했어요", "\n\n".join(errors))

    def import_finished(self):
        # 문서 읽기 스레드 참조와 화면 대기 상태를 정리함.
        if self.import_thread:
            self.import_thread.deleteLater()
            self.import_thread = None
        self.set_import_busy(False)

    def remove_documents(self):
        # 준비 목록에서 선택한 문서를 제거하고 목록을 갱신함.
        indexes = sorted((self.document_list.row(item)
                          for item in self.document_list.selectedItems()), reverse=True)
        for index in indexes:
            self.prepared_documents.pop(index)
        self.refresh_home_documents()

    def preview_home_document(self, item):
        # 준비 목록에서 선택한 문서를 원문 뷰어로 표시함.
        index = self.document_list.row(item)
        if index >= 0:
            doc = self.prepared_documents[index]
            SourceDialog(self.prepared_documents, doc["id"], parent=self).exec()

    def start_meeting(self):
        # 준비 문서를 회의 자료로 복사하고 회의 화면과 백엔드를 시작함.
        if self.import_thread is not None:
            return
        self.documents = deepcopy(self.prepared_documents)
        self.meeting_title.setText(self.meeting_name_input.text().strip() or "새 회의")
        self.materials_button.setText(f"참고 자료 {len(self.documents)}개")
        names = [doc["name"] for doc in self.documents[:2]]
        extra = f" 외 {len(self.documents) - 2}개" if len(self.documents) > 2 else ""
        self.material_names.setText(" · ".join(names) + extra if names else "등록된 자료 없음")
        self.stack.setCurrentWidget(self.meeting_root)
        self.begin_backend_session()

    def begin_backend_session(self):
        # 새 회의 ID와 문서 스냅샷을 백엔드에 전달한 뒤 실행함.
        self.session_id = uuid4().hex
        self.backend.prepare_session({
            "session_id": self.session_id,
            "title": self.meeting_title.text(),
            "documents": deepcopy(self.documents),
        })
        self.backend.start()

    @Slot(str)
    def on_backend_error(self, message):
        # 백엔드 오류를 콘솔에 기록하고 화면 상태 문구로 안내함.
        logging.getLogger(__name__).warning("Backend: %s", message)
        self.processing.setText(f"연결 확인 필요 · {message}")

    def accepts_event(self, data, validator):
        # 결과 형식을 검사하고 다른 회의의 결과를 제외함.
        try:
            validator(data)
        except ValueError as error:
            self.on_backend_error(str(error))
            return False
        # 이전 버전 데모는 session_id가 없다. 실제 연결에서는 반드시 포함한다.
        return "session_id" not in data or data["session_id"] == self.session_id

    def prepare_new_meeting(self):
        # 진행 중인 회의를 종료하고 새 회의 준비 화면으로 이동함.
        if self.state in ("running", "paused"):
            result = QMessageBox.question(self, "새 회의 준비", "현재 회의를 종료하고 준비 화면으로 돌아갈까요?")
            if result != QMessageBox.StandardButton.Yes:
                return
        self.backend.stop()
        self.desktop_popup.hide()
        self.stack.setCurrentWidget(self.home_page)

    def setup_tray(self):
        # 프로그램 아이콘과 트레이의 복원·종료 메뉴를 구성함.
        pixmap = QPixmap(32, 32)
        pixmap.fill(QColor("#133046"))
        painter = QPainter(pixmap)
        painter.setPen(QColor("#F1E4B3"))
        painter.setFont(QFont("Arial", 18, QFont.Weight.Bold))
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "M")
        painter.end()
        self.setWindowIcon(QIcon(pixmap))
        self.tray = QSystemTrayIcon(QIcon(pixmap), self)
        self.tray.setToolTip("회의 도우미")
        menu = QMenu(self)
        open_action = QAction("회의 창 열기", self)
        open_action.triggered.connect(self.restore_window)
        menu.addAction(open_action)
        quit_action = QAction("프로그램 종료", self)
        quit_action.triggered.connect(self.close)
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def tray_activated(self, reason):
        # 트레이 활성화 동작에 따라 메인 창을 복원함.
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_window()

    def restore_window(self):
        # 최소화한 메인 창을 복원하고 앞으로 표시함.
        if self.closing:
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.desktop_popup.hide()

    def build_ui(self):
        # 회의 도구 모음·분할 화면·알림 영역과 타이머를 구성함.
        root = QWidget()
        root.setObjectName("AppRoot")
        self.meeting_root = root
        self.stack.addWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(18)

        header = QFrame()
        header.setObjectName("Header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(22, 14, 18, 14)
        title_layout = QVBoxLayout()
        title_layout.setSpacing(2)
        title_layout.addWidget(label("회의 도우미", "HeaderSmall"))
        self.meeting_title = label(self.backend.data["meeting"]["title"], "MeetingTitle")
        self.meeting_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_layout.addWidget(self.meeting_title)
        header_layout.addLayout(title_layout, 1)
        header_layout.addWidget(label(self.ui_info.get("mode_label", "데모 데이터"), "DemoBadge"))
        self.state_badge = label("전사 중", "LiveStatus")
        header_layout.addWidget(self.state_badge)
        self.clock = label("12:48", "Clock")
        self.clock.setMinimumWidth(68)
        header_layout.addWidget(self.clock)
        self.pause_button = button("일시정지", self.backend.toggle_pause)
        self.end_button = button("회의 종료", self.confirm_end)
        header_layout.addWidget(self.pause_button)
        header_layout.addWidget(self.end_button)
        layout.addWidget(header)

        toolbar = QHBoxLayout()
        self.materials_button = button(f"참고 자료 {len(self.documents)}개", self.show_materials, "Link")
        toolbar.addWidget(self.materials_button)
        if hasattr(self.backend, "ask_question"):
            toolbar.addWidget(button("문서 질문", self.open_question))
            toolbar.addWidget(button("전사 저장", self.export_transcript))
        self.material_names = label("", "Muted")
        toolbar.addWidget(self.material_names)
        toolbar.addStretch()
        self.notification_status = label("알림 켜짐", "Muted")
        toolbar.addWidget(self.notification_status)
        self.mute_button = button("잠시 끄기", self.toggle_notifications)
        toolbar.addWidget(self.mute_button)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.build_transcript_panel())
        splitter.addWidget(self.build_card_panel())
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([760, 500])
        layout.addWidget(splitter, 1)
        footer = QHBoxLayout()
        footer.addWidget(label(self.ui_info.get("footer", "가상 데이터로 UI를 확인하는 중"), "Muted"))
        footer.addStretch()
        footer.addWidget(button("새 회의 준비", self.prepare_new_meeting, "Small"))
        footer.addWidget(button(self.ui_info.get("restart_label", "데모 다시 시작"), self.confirm_restart, "Small"))
        layout.addLayout(footer)

        # 화면 위에 뜨는 알림. 소리 없이 표시하고 앱 안에서 위치를 유지한다.
        self.toast = QFrame(root)
        self.toast.setObjectName("Toast")
        self.toast.setMaximumWidth(420)
        toast_layout = QHBoxLayout(self.toast)
        toast_layout.setContentsMargins(10, 6, 8, 6)
        self.toast_open = button("", self.open_toast, "ToastOpen")
        toast_layout.addWidget(self.toast_open, 1)
        toast_layout.addWidget(button("×", self.hide_toast, "Small", "알림 닫기"))
        self.toast.hide()
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(self.hide_toast)
        self.mute_timer = QTimer(self)
        self.mute_timer.setSingleShot(True)
        self.mute_timer.timeout.connect(self.enable_notifications)

    def open_question(self):
        if self.backend.state == "stopped":
            QMessageBox.information(self, "문서 질문", "회의를 시작하거나 문서 질의응답 모드로 실행하세요.")
            return
        if not hasattr(self, "question_dialog"):
            self.question_dialog = QDialog(self)
            self.question_dialog.setWindowTitle("등록 문서 질의응답")
            self.question_dialog.resize(720, 560)
            layout = QVBoxLayout(self.question_dialog)
            self.question_input = QLineEdit()
            self.question_input.setPlaceholderText("회의록에 대해 질문하세요")
            layout.addWidget(self.question_input)
            self.question_send = button("질문", self.send_question, "Primary")
            layout.addWidget(self.question_send)
            self.question_input.returnPressed.connect(self.send_question)
            self.answer_text = QPlainTextEdit()
            self.answer_text.setReadOnly(True)
            layout.addWidget(self.answer_text, 1)
            layout.addWidget(button("닫기", self.question_dialog.hide))
        self.question_dialog.show()
        self.question_dialog.raise_()

    def send_question(self):
        if not self.question_send.isEnabled():
            return
        question = self.question_input.text().strip()
        if not question:
            return
        if self.backend.ask_question(question):
            self.question_send.setEnabled(False)
            self.answer_text.setPlainText("검색 및 답변 생성 중...")
        else:
            self.answer_text.setPlainText("검색을 시작할 수 없습니다. 회의 상태와 오류 메시지를 확인하세요.")

    def show_answer(self, result):
        if not hasattr(self, "answer_text"):
            return
        lines = [result["answer"], "", "검색된 원문 근거:"]
        for i, hit in enumerate(result.get("hits", []), 1):
            lines.append(f"[자료 {i}] {hit['filename']} / {hit['page']}쪽·구역\n{hit['text']}\n")
        self.answer_text.setPlainText("\n".join(lines))
        self.question_send.setEnabled(True)

    def invalidate_cards(self, utterance_id):
        ids = [key for key, card in self.cards.items() if card["utterance_id"] == utterance_id]
        if not ids:
            return
        for key in ids:
            self.cards.pop(key, None)
            self.card_states.pop(key, None)
            self.unread_cards.discard(key)
            self.expanded_cards.discard(key)
        if self.toast_card_id in ids:
            self.hide_toast()
        self.render_cards()
        if self.desktop_popup.isVisible():
            self.desktop_popup.present()

    def export_transcript(self):
        from pathlib import Path
        from datetime import datetime
        path, _ = QFileDialog.getSaveFileName(self, "확정 전사 저장", "transcript.md", "Markdown (*.md)")
        if not path:
            return
        lines = ["# " + self.meeting_title.text(), "", "저장 시각: " + datetime.now().isoformat(timespec="seconds"),
                 "", "## 확정 전사 (AI 생성 회의록 아님)", ""]
        if getattr(self.backend, "config", {}).get("mode") == "replay":
            lines.append("**모델 없는 가상 재생 데이터**")
        for item in sorted(self.transcripts.values(), key=lambda x: x["start_seconds"]):
            if item["is_final"]:
                lines.append(f"- [{time_text(item['start_seconds'])}] {item.get('speaker') or '화자 미확인'}: {item['text']}")
        try:
            Path(path).write_text("\n".join(lines), encoding="utf-8")
        except OSError as error:
            QMessageBox.warning(self, "저장 실패", str(error))

    def build_transcript_panel(self):
        # 전사문 목록과 진행 상태를 표시할 패널을 구성함.
        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setMinimumWidth(420)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 20, 20, 18)
        heading = QHBoxLayout()
        heading.addWidget(label("실시간 전사", "Heading"))
        heading.addStretch()
        self.follow_button = button("최신 발언 ↓", self.follow_latest, "Small")
        heading.addWidget(self.follow_button)
        layout.addLayout(heading)
        self.transcript_scroll = QScrollArea()
        self.transcript_scroll.setWidgetResizable(True)
        container = QWidget()
        self.transcript_layout = QVBoxLayout(container)
        self.transcript_layout.setContentsMargins(0, 6, 6, 6)
        self.transcript_layout.setSpacing(14)
        self.transcript_layout.addStretch()
        self.transcript_scroll.setWidget(container)
        layout.addWidget(self.transcript_scroll, 1)
        self.processing = label("음성을 듣고 있어요", "Muted", True)
        layout.addWidget(self.processing)
        return panel

    def build_card_panel(self):
        # 근거 카드 탭과 읽음 제어 영역을 구성함.
        panel = QWidget()
        panel.setMinimumWidth(470)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(label("근거 확인", "Heading"))
        header.addStretch()
        self.count_badge = label("0건", "Count")
        header.addWidget(self.count_badge)
        layout.addLayout(header)
        tabs = QHBoxLayout()
        self.tab_group = QButtonGroup(self)
        self.pending_tab = button("확인할 내용  0", lambda: self.select_tab("pending"), "Tab")
        self.deferred_tab = button("나중에 확인  0", lambda: self.select_tab("deferred"), "Tab")
        self.pending_dot = label("", "UnreadDot")
        self.deferred_dot = label("", "UnreadDot")
        self.pending_dot.setFixedSize(8, 8)
        self.deferred_dot.setFixedSize(8, 8)
        for item, dot in ((self.pending_tab, self.pending_dot), (self.deferred_tab, self.deferred_dot)):
            item.setCheckable(True)
            self.tab_group.addButton(item)
            tabs.addWidget(item)
            tabs.addWidget(dot)
            dot.hide()
        self.pending_tab.setChecked(True)
        tabs.addStretch()
        self.read_all_button = button("모두 읽음", self.mark_all_read, "Small")
        tabs.addWidget(self.read_all_button)
        layout.addLayout(tabs)
        self.card_scroll = QScrollArea()
        self.card_scroll.setWidgetResizable(True)
        container = QWidget()
        self.card_layout = QVBoxLayout(container)
        self.card_layout.setContentsMargins(0, 0, 6, 8)
        self.card_layout.setSpacing(14)
        self.card_layout.addStretch()
        self.card_scroll.setWidget(container)
        layout.addWidget(self.card_scroll, 1)
        return panel

    @Slot()
    def reset_view(self):
        # 기존 전사·카드·읽음 상태를 비우고 새 회의 화면을 초기화함.
        self.hide_toast()
        if hasattr(self, "question_dialog"):
            self.question_dialog.hide()
            self.question_send.setEnabled(True)
            self.answer_text.clear()
        self.transcripts.clear()
        self.transcript_widgets.clear()
        self.cards.clear()
        self.card_states.clear()
        self.expanded_cards.clear()
        self.unread_cards.clear()
        if hasattr(self, "desktop_popup"):
            self.desktop_popup.reset()
        clear_layout(self.transcript_layout)
        self.transcript_layout.addStretch()
        self.active_tab = "pending"
        self.pending_tab.setChecked(True)
        self.render_cards()

    @Slot(dict)
    def on_transcript(self, data):
        # 전사 결과를 검증하고 발화 ID별로 화면을 추가하거나 갱신함.
        if not self.accepts_event(data, validate_transcript):
            return
        utterance_id = data["id"]
        scrollbar = self.transcript_scroll.verticalScrollBar()
        following = scrollbar.value() >= scrollbar.maximum() - 40
        self.transcripts[utterance_id] = dict(data)
        if utterance_id in self.transcript_widgets:
            self.transcript_widgets[utterance_id].update_data(data)
        else:
            item = TranscriptItem(data)
            self.transcript_widgets[utterance_id] = item
            ordered = sorted(self.transcripts, key=lambda key: self.transcripts[key]["start_seconds"])
            self.transcript_layout.insertWidget(ordered.index(utterance_id), item)
        latest_id = max(self.transcripts, key=lambda key: self.transcripts[key]["start_seconds"])
        for key, item in self.transcript_widgets.items():
            item.set_latest(key == latest_id)
        if following:
            QTimer.singleShot(0, self.follow_latest)
        if any(card["utterance_id"] == utterance_id for card in self.cards.values()):
            self.render_cards()

    @Slot(dict)
    def on_transcript_removed(self, data):
        # STT가 대체하거나 버린 초안만 삭제하고 확정문·연결 카드 상태를 보존함.
        if data.get("session_id") != self.session_id:
            return
        uid = data.get("id")
        if self.transcripts.get(uid, {}).get("is_final"):
            return
        self.transcripts.pop(uid, None)
        item = self.transcript_widgets.pop(uid, None)
        if item:
            self.transcript_layout.removeWidget(item)
            item.deleteLater()
        latest = max(self.transcripts, key=lambda key: self.transcripts[key]["start_seconds"], default=None)
        for key, widget in self.transcript_widgets.items():
            widget.set_latest(key == latest)

    @Slot(dict)
    def on_analysis(self, data):
        # 팀 판단 결과를 해당 정본 아래에 표시하고 근거 카드로 오인하지 않도록 구분함.
        if data.get("session_id") != self.session_id or data.get("id") not in self.transcripts:
            return
        judged = data["judge"]
        names = {"SMALL_TALK": "일상 대화", "ACKNOWLEDGEMENT": "응답",
                 "INFORMATION": "정보 전달", "QUESTION": "질문", "PROPOSAL": "제안",
                 "DECISION": "결정", "CHANGE": "변경", "REFERENCE": "자료 참조", "OTHER": "기타", "RULE": "규칙 기반 판단"}
        category = names.get(judged.get("utterance_type"), "유형 미지정")
        action = "근거 검토 대상 · 검색 요청" if judged["should_analyze"] else "후속 분석 생략"
        prefix = "검증용 재생 결과 · " if data.get("replay") else ""
        uid = data["id"]
        self.transcripts[uid]["analysis_text"] = f"{prefix}{category} · {action}"
        self.transcript_widgets[uid].update_data(self.transcripts[uid])

    @Slot(dict)
    def on_card(self, data):
        # 카드 형식과 출처를 검증하고 목록·신규 표시·알림을 갱신함.
        if not self.accepts_event(data, validate_card):
            return
        document = next((doc for doc in self.documents
                         if doc["id"] == data["document_id"]), None)
        if document is None:
            self.on_backend_error(f"등록되지 않은 document_id: {data['document_id']}")
            return
        if data["page"] > len(document["pages"]):
            self.on_backend_error(f"문서 범위를 벗어난 page: {data['page']}")
            return
        card_id = data["id"]
        is_new = card_id not in self.cards
        self.cards[card_id] = dict(data)
        self.card_states.setdefault(card_id, "pending")
        if is_new:
            self.unread_cards.add(card_id)
        self.render_cards()
        if self.desktop_popup.isVisible():
            self.desktop_popup.present()
        if is_new and not self.notifications_muted and self.state == "running":
            self.show_toast(card_id)

    def make_card(self, card_id):
        # 저장된 결과와 연결 발화·문서를 사용해 카드 위젯을 생성함.
        data = self.cards[card_id]
        document = next((doc for doc in self.documents if doc["id"] == data["document_id"]), None)
        name = document["name"] if document else "자료를 찾을 수 없음"
        card = EvidenceCard(
            data, self.transcripts.get(data["utterance_id"], {}), name,
            deferred=self.card_states[card_id] == "deferred",
            expanded=card_id in self.expanded_cards,
            unread=card_id in self.unread_cards,
        )
        card.status_requested.connect(self.set_card_status)
        card.expansion_changed.connect(self.remember_expansion)
        card.source_requested.connect(
            lambda document_id, page, key=card_id: self.open_card_source(key, document_id, page)
        )
        card.utterance_requested.connect(self.show_utterance)
        return card

    def render_cards(self):
        # 펼침 상태와 사용자 분류는 데이터 갱신 시에도 보존한다.
        # 현재 탭과 카드 상태에 맞게 근거 카드 목록을 다시 구성함.
        old_scroll = self.card_scroll.verticalScrollBar().value()
        clear_layout(self.card_layout)
        self.card_widgets.clear()
        counts = {state: list(self.card_states.values()).count(state)
                  for state in ("pending", "deferred")}
        self.pending_tab.setText(f"확인할 내용  {counts['pending']}")
        self.deferred_tab.setText(f"나중에 확인  {counts['deferred']}")
        self.count_badge.setText(f"{counts['pending'] + counts['deferred']}건")
        for card_id, data in self.cards.items():
            if self.card_states[card_id] != self.active_tab:
                continue
            card = self.make_card(card_id)
            self.card_widgets[card_id] = card
            self.card_layout.addWidget(card)
        if not self.card_widgets:
            message = "지금 확인할 내용이 없어요." if self.active_tab == "pending" else "나중에 확인할 내용이 없어요."
            if self.active_tab == "pending":
                message = self.ui_info.get("empty_evidence", message)
            self.card_layout.addWidget(label(message, "Empty", True))
        self.card_layout.addStretch()
        self.refresh_unread_indicators()
        QTimer.singleShot(0, lambda: self.card_scroll.verticalScrollBar().setValue(old_scroll))

    def select_tab(self, state):
        # 확인 대기 또는 나중에 확인 탭을 선택하고 목록을 갱신함.
        self.active_tab = state
        self.pending_tab.setChecked(state == "pending")
        self.deferred_tab.setChecked(state == "deferred")
        self.render_cards()

    @Slot(str, str)
    def set_card_status(self, card_id, state):
        # 카드의 대기·보류·닫기 상태와 관련 표시를 갱신함.
        self.card_states[card_id] = state
        if state == "dismissed":
            self.unread_cards.discard(card_id)
        if self.toast_card_id == card_id:
            self.hide_toast()
        self.render_cards()
        if self.desktop_popup.isVisible():
            self.desktop_popup.present()

    @Slot(str, bool)
    def remember_expansion(self, card_id, expanded):
        # 카드의 펼침 상태를 저장하고 상세 확인 시 읽음 처리함.
        if expanded:
            self.expanded_cards.add(card_id)
            self.mark_read(card_id)
        else:
            self.expanded_cards.discard(card_id)
        other = self.card_widgets.get(card_id)
        if other:
            other.set_expanded(expanded)

    def refresh_unread_indicators(self):
        # 각 탭의 미확인 카드 여부에 따라 빨간 점을 갱신함.
        pending = any(self.card_states.get(key) == "pending" for key in self.unread_cards)
        deferred = any(self.card_states.get(key) == "deferred" for key in self.unread_cards)
        self.pending_dot.setVisible(pending)
        self.deferred_dot.setVisible(deferred)
        self.pending_tab.setAccessibleName("확인할 내용 · 신규 있음" if pending else "확인할 내용")
        self.deferred_tab.setAccessibleName("나중에 확인 · 신규 있음" if deferred else "나중에 확인")
        self.pending_dot.setToolTip("아직 열어보지 않은 카드가 있어요")
        self.deferred_dot.setToolTip("아직 열어보지 않은 카드가 있어요")
        self.read_all_button.setEnabled(any(self.card_states.get(key) == self.active_tab
                                             for key in self.unread_cards))

    def mark_read(self, card_id):
        # 지정한 카드만 읽음 처리하고 신규 표시를 갱신함.
        self.unread_cards.discard(card_id)
        if self.toast_card_id == card_id:
            self.hide_toast()
        widget = self.card_widgets.get(card_id)
        if widget:
            widget.set_unread(False)
        if self.desktop_popup.isVisible():
            self.desktop_popup.present()
        self.refresh_unread_indicators()

    def mark_all_read(self):
        # 현재 탭에 속한 카드를 모두 읽음 처리함.
        for key in list(self.unread_cards):
            if self.card_states.get(key) == self.active_tab:
                self.mark_read(key)

    def show_toast(self, card_id):
        # 창 상태에 따라 내부 알림 또는 최소화 카드 팝업을 표시함.
        if self.isMinimized() or not self.isVisible():
            self.desktop_popup.present()
            return
        self.toast_card_id = card_id
        topic = self.cards[card_id]["topic"]
        self.toast_open.setText(f"확인할 내용이 있어요\n{topic} · 눌러서 카드 확인")
        self.toast.adjustSize()
        self.position_toast()
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start(7000)

    def hide_toast(self):
        # 화면 내부 알림을 숨기고 알림 타이머를 정리함.
        self.toast_timer.stop()
        self.toast.hide()
        self.toast_card_id = None

    def position_toast(self):
        # 창 크기에 맞춰 내부 알림 위치를 조정함.
        root = self.meeting_root
        self.toast.move(root.width() - self.toast.width() - 28,
                        root.height() - self.toast.height() - 56)

    def open_toast(self):
        # 내부 알림에 연결된 카드를 메인 화면에서 열도록 요청함.
        card_id = self.toast_card_id
        self.hide_toast()
        self.open_card(card_id)

    def open_card(self, card_id):
        # 창을 복원하고 해당 카드를 펼친 뒤 읽음 처리함.
        if card_id not in self.cards or self.card_states[card_id] == "dismissed":
            return
        self.restore_window()
        self.expanded_cards.add(card_id)
        self.mark_read(card_id)
        self.select_tab(self.card_states[card_id])
        QTimer.singleShot(0, lambda: self.scroll_to_card(card_id))

    def scroll_to_card(self, card_id):
        # 카드 목록을 지정한 카드가 보이는 위치로 이동함.
        widget = self.card_widgets.get(card_id)
        if widget:
            self.card_scroll.ensureWidgetVisible(widget, 0, 12)

    def toggle_notifications(self):
        # 알림을 일시 음소거하거나 즉시 다시 활성화함.
        if self.notifications_muted:
            self.enable_notifications()
            return
        self.notifications_muted = True
        self.notification_status.setText("알림 5분간 꺼짐")
        self.mute_button.setText("다시 켜기")
        self.hide_toast()
        self.desktop_popup.hide()
        self.mute_timer.start(5 * 60 * 1000)

    def enable_notifications(self):
        # 알림 음소거를 해제하고 버튼 표시를 복원함.
        self.mute_timer.stop()
        self.notifications_muted = False
        self.notification_status.setText("알림 켜짐")
        self.mute_button.setText("잠시 끄기")

    @Slot(str)
    def on_state(self, state):
        # 백엔드 실행 상태에 맞게 제어 버튼과 팝업 상태를 갱신함.
        self.state = state
        self.state_badge.setText({"running": "문서 검색 중" if getattr(self.backend, "config", {}).get("mode") == "qa" else "전사 중", "paused": "일시정지", "stopped": "종료됨"}[state])
        self.pause_button.setText("재개" if state == "paused" else "일시정지")
        self.pause_button.setEnabled(state != "stopped" and getattr(self.backend, "config", {}).get("mode") != "qa")
        self.end_button.setEnabled(state != "stopped")
        if state == "stopped" and hasattr(self, "question_send") and not self.question_send.isEnabled():
            self.question_send.setEnabled(True)
            self.answer_text.setPlainText("회의가 종료되어 질문 처리가 중단되었습니다.")
        if state != "running":
            self.hide_toast()
            self.desktop_popup.hide()

    @Slot(int)
    def on_elapsed(self, seconds):
        # 백엔드가 전달한 경과 시간을 화면에 표시함.
        self.clock.setText(time_text(seconds))

    def follow_latest(self):
        # 전사 목록을 가장 최근 발언 위치로 스크롤함.
        scrollbar = self.transcript_scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    @Slot(str)
    def show_utterance(self, utterance_id):
        # 연결된 발화를 화면에 보이게 이동하고 포커스를 지정함.
        item = self.transcript_widgets.get(utterance_id)
        if item:
            self.transcript_scroll.ensureWidgetVisible(item, 0, 24)
            item.setFocus(Qt.FocusReason.OtherFocusReason)

    def show_materials(self):
        # 현재 회의의 참고 자료 목록과 원문 뷰어를 표시함.
        if not self.documents:
            QMessageBox.information(self, "참고 자료", "등록된 문서가 없어요. 새 회의 준비 화면에서 추가할 수 있어요.")
            return
        SourceDialog(self.documents, parent=self).exec()

    @Slot(str, int)
    def show_source(self, document_id, page):
        # 문서 ID와 페이지 범위를 확인한 뒤 해당 원문을 표시함.
        document = next((doc for doc in self.documents if doc["id"] == document_id), None)
        if not document or not 1 <= page <= len(document["pages"]):
            QMessageBox.information(self, "근거 확인", "연결된 자료나 페이지를 찾을 수 없어요.")
            return
        parent = self.desktop_popup if self.desktop_popup.isVisible() else self
        SourceDialog(self.documents, document_id, page, parent).exec()

    def open_card_source(self, card_id, document_id, page):
        # 선택 카드만 읽음 처리하고 연결된 원문을 표시함.
        self.mark_read(card_id)
        self.show_source(document_id, page)

    def confirm_end(self):
        # 회의 종료 의사를 확인하고 백엔드 실행을 종료함.
        result = QMessageBox.question(
            self, "회의 종료", "회의를 종료할까요? 현재 전사문과 카드는 화면에 남습니다.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result == QMessageBox.StandardButton.Yes:
            self.backend.stop()

    def confirm_restart(self):
        # 상태 초기화 의사를 확인하고 새 회의 세션으로 다시 실행함.
        result = QMessageBox.question(
            self, "회의 다시 시작", "전사문과 카드 상태를 초기화하고 회의를 다시 시작할까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result == QMessageBox.StandardButton.Yes:
            self.begin_backend_session()

    def resizeEvent(self, event):
        # 창 크기 변경 후 내부 알림 위치를 다시 조정함.
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.position_toast()

    def changeEvent(self, event):
        # 최소화·복원 상태에 맞춰 독립 카드 팝업을 제어함.
        super().changeEvent(event)
        if (event.type() == QEvent.Type.WindowStateChange
                and hasattr(self, "desktop_popup") and not self.closing):
            if self.isMinimized() and self.toast_card_id in self.unread_cards:
                card_id = self.toast_card_id
                self.hide_toast()
                if not self.notifications_muted:
                    QTimer.singleShot(0, lambda: self.desktop_popup.present() if not self.closing else None)
            elif not self.isMinimized():
                self.desktop_popup.hide()

    def closeEvent(self, event):
        # 백엔드·문서 스레드·팝업·트레이·타이머를 정리하고 종료함.
        if self.closing:
            event.accept()
            return
        self.closing = True
        self.backend.stop()
        self.desktop_popup.hide()
        self.desktop_popup.deleteLater()
        self.tray.hide()
        if self.import_thread:
            self.import_thread.requestInterruption()
            self.import_thread.wait()
        self.mute_timer.stop()
        self.toast_timer.stop()
        super().closeEvent(event)


def load_backend(spec):
    # 지정한 로컬 모듈의 factory를 호출해 팀 백엔드를 생성함.
    """명시적으로 선택한 로컬 모듈의 factory()를 호출한다."""
    module_name, separator, factory_name = spec.partition(":")
    if not separator or not module_name or not factory_name:
        raise ValueError("--backend는 module:factory 형식이어야 합니다.")
    return getattr(importlib.import_module(module_name), factory_name)()


def main():
    # 실행 인수·글꼴·테마·백엔드를 구성하고 Qt 이벤트 루프를 실행함.
    from pathlib import Path

    parser = argparse.ArgumentParser(description="회의 도우미 UI")
    parser.add_argument("--backend", help="팀 백엔드 factory. 예: examples.team_backend:create_backend")
    args = parser.parse_args()

    print(f"Meeting Assistant v{APP_VERSION}", flush=True)
    print(f"Running: {Path(__file__).resolve()}", flush=True)
    app = QApplication(sys.argv)
    app.setApplicationName("Meeting Assistant")
    app.setStyle("Fusion")
    families = QFontDatabase.families()
    family = next((name for name in ("Malgun Gothic", "Noto Sans CJK KR", "Noto Sans KR", "Apple SD Gothic Neo")
                   if name in families), app.font().family())
    app.setFont(QFont(family, 10))
    app.setStyleSheet(STYLESHEET)
    backend = load_backend(args.backend) if args.backend else MockBackend()
    window = MeetingWindow(backend=backend)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
