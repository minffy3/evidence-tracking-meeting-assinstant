"""Figma 시안과 같은 Adobe 팔레트와 Qt 스타일."""

NAVY = "#133046"
TEAL = "#15959F"
CREAM = "#F1E4B3"
SALMON = "#F4A090"
CORAL = "#F26144"

STYLESHEET = """
QMainWindow, QWidget#AppRoot { background: #F5F7F9; }
QWidget { color: #133046; font-size: 15px; }
QLabel { background: transparent; }
QLabel#Muted { color: #536879; font-size: 13px; }
QLabel#Heading { font-size: 21px; font-weight: 700; }
QLabel#MeetingTitle { color: #F1E4B3; font-size: 24px; font-weight: 700; }
QLabel#HeaderSmall { color: #F1E4B3; font-size: 12px; }
QLabel#Clock { color: #F1E4B3; font-size: 20px; font-weight: 700; }
QFrame#Header { background: #133046; border-radius: 16px; }
QLabel#LiveStatus { background: #15959F; color: white; padding: 7px 12px; border-radius: 8px; font-weight: 700; }
QLabel#DemoBadge { color: #F1E4B3; font-size: 12px; }
QFrame#Panel, QFrame#EvidenceCard { background: white; border: 1px solid #DFE6EB; border-radius: 16px; }
QFrame#Speech { border: 0; border-bottom: 1px solid #E5EBEF; background: white; border-radius: 0; }
QFrame#Speech[latest="true"] { background: #F0F8F8; border: 2px solid #15959F; border-radius: 14px; }
QLabel#SpeechText { font-size: 17px; color: #536879; }
QFrame#Speech[latest="true"] QLabel#SpeechText { font-size: 23px; font-weight: 700; color: #133046; }
QLabel#SpeechTime { color: #536879; font-size: 13px; }
QLabel#Latest { background: #F1E4B3; color: #133046; padding: 5px 9px; border-radius: 6px; font-size: 12px; }
QLabel#Partial { color: #536879; font-size: 12px; }
QLabel#Flag { background: #F4A090; color: #133046; padding: 5px 9px; border-radius: 7px; font-size: 13px; font-weight: 700; }
QLabel#Question { font-size: 23px; font-weight: 700; }
QLabel#Date { font-size: 27px; font-weight: 700; }
QLabel#NewDate { font-size: 27px; color: #F26144; font-weight: 700; }
QFrame#Comparison { border: 1px solid #DFE6EB; border-radius: 12px; background: white; }
QLabel#Count { background: #133046; color: white; padding: 5px 10px; border-radius: 7px; font-weight: 700; }
QLabel#Empty { color: #536879; font-size: 15px; padding: 30px 10px; }
QPushButton { background: white; color: #133046; border: 1px solid #DFE6EB; border-radius: 9px; padding: 10px 14px; font-weight: 500; }
QPushButton:hover { background: #EFF6F7; border-color: #15959F; }
QPushButton:pressed { background: #DDEEEF; }
QPushButton:disabled { background: #EFF1F4; color: #788591; border-color: #E2E6EB; }
QPushButton:focus { border: 2px solid #15959F; }
QPushButton#Primary { background: #15959F; color: white; border-color: #15959F; font-size: 18px; font-weight: 700; }
QPushButton#Primary:hover { background: #127F88; }
QPushButton#Primary:disabled { background: #A4BCC0; border-color: #A4BCC0; }
QPushButton#Link { background: transparent; border: 0; padding: 5px 0; text-align: left; color: #133046; text-decoration: underline; }
QPushButton#Tab { border: 0; border-bottom: 3px solid transparent; border-radius: 0; background: transparent; color: #536879; padding: 10px 4px; }
QPushButton#Tab:checked { color: #133046; border-bottom-color: #15959F; font-weight: 700; }
QPushButton#Small { font-size: 12px; padding: 6px 9px; }
QPushButton#ToastOpen { background: transparent; border: 0; text-align: left; font-size: 15px; padding: 8px; }
QFrame#Toast { background: white; border: 2px solid #15959F; border-radius: 12px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 3px 0; }
QScrollBar::handle:vertical { background: #CBD5DF; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QSplitter::handle { background: transparent; }
QSplitter::handle:horizontal { width: 18px; }
QDialog { background: #F5F7F9; }
QPlainTextEdit, QListWidget, QComboBox { background: white; border: 1px solid #DFE6EB; border-radius: 8px; padding: 10px; }
QListWidget::item { padding: 10px; }
QListWidget::item:selected { background: #F0F8F8; color: #133046; }
QToolTip { color: #133046; background: #F1E4B3; border: 1px solid #DFE6EB; padding: 5px; }
QLineEdit { background: white; border: 1px solid #DFE6EB; border-radius: 10px; padding: 12px; font-size: 18px; }
QLineEdit:focus { border: 2px solid #15959F; }
QLabel#HomeTitle { font-size: 32px; font-weight: 700; }
QLabel#DemoNotice { color: #536879; background: #F1E4B3; padding: 12px; border-radius: 10px; font-size: 13px; }
QLabel#UnreadDot { background: #D92D20; border-radius: 4px; }
QLabel#UnreadBadge { color: #B42318; font-size: 12px; font-weight: 700; }
QFrame#PopupDeck { background: transparent; border: 0; }
QPushButton#ReferenceDismiss { background: transparent; color: #536879; border: 0; padding: 0; font-size: 18px; }
QPushButton#ReferenceDismiss:hover { background: #EDF3F5; color: #133046; border-radius: 6px; }
QLabel#PopupOverflow { color: #133046; background: #F1E4B3; padding: 4px 10px; border-radius: 7px; font-size: 12px; }
"""
