"""선택한 문서의 텍스트를 읽어 UI 문서 목록에 등록한다."""

from hashlib import sha256
from pathlib import Path

from PySide6.QtCore import QThread, Signal


def read_document(filename):
    # 지원 문서에서 원문을 추출하고 ID·페이지·경로 정보를 반환함.
    path = Path(filename).resolve()
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp949")
        pages = [text]
    elif suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("암호가 걸린 PDF는 암호를 해제한 뒤 추가해 주세요.")
        pages = [page.extract_text() or "" for page in reader.pages]
    elif suffix == ".docx":
        from docx import Document

        doc = Document(path)
        parts = [paragraph.text for paragraph in doc.paragraphs]
        for table in doc.tables:
            parts.extend(" | ".join(cell.text for cell in row.cells) for row in table.rows)
        pages = ["\n".join(parts)]
    else:
        raise ValueError("TXT, MD, PDF, DOCX 파일을 선택해 주세요.")
    if not any(page.strip() for page in pages):
        raise ValueError("텍스트가 없거나 스캔 문서예요. 텍스트가 있는 파일을 추가해 주세요.")
    return {
        "id": "import-" + sha256(str(path).encode("utf-8")).hexdigest()[:20],
        "name": path.name,
        "path": str(path),
        "pages": pages,
        "is_demo": False,
        "page_label": "쪽" if suffix == ".pdf" else "구역",
    }


class DocumentImportThread(QThread):
    loaded = Signal(list, list)

    def __init__(self, filenames, parent=None):
        # 읽을 문서 경로와 스레드 상태를 초기화함.
        super().__init__(parent)
        self.filenames = filenames

    def run(self):
        # 문서별 텍스트를 읽고 성공 문서와 오류 목록을 전달함.
        documents, errors = [], []
        for filename in self.filenames:
            if self.isInterruptionRequested():
                break
            try:
                documents.append(read_document(filename))
            except Exception as error:
                errors.append(f"{Path(filename).name}\n{error}")
        self.loaded.emit(documents, errors)
