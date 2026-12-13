"""회의록 읽기와 단순한 Markdown 단락 분할."""
import hashlib
import io
import re
from pathlib import Path

SUPPORTED = {".md", ".txt", ".docx", ".pdf"}


def read_document(filename, data):
    """업로드된 바이트를 텍스트로 변환합니다."""
    extension = Path(filename).suffix.lower()
    if extension in (".md", ".txt"):
        return data.decode("utf-8-sig")
    if extension == ".docx":
        from docx import Document
        document = Document(io.BytesIO(data))
        sections = []
        for paragraph in document.paragraphs:
            if paragraph.text.strip():
                sections.append(paragraph.text.strip())
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                sections.append(" | ".join(cells))
        return "\n".join(sections)
    if extension == ".pdf":
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            return "\n".join(page.get_text() for page in pdf)
    raise ValueError("MD, TXT, DOCX, PDF 파일만 등록할 수 있습니다.")


def meeting_id(text, filename):
    match = re.search(r"회의\s*ID\s*:\s*([^\n]+)", text)
    if match:
        return match.group(1).strip()[:100]
    return Path(filename).stem[:100]


def meeting_date(text):
    match = re.search(r"(?:일시|회의일)\s*:\s*(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else "미상"


def split_text(text, size, overlap):
    """긴 텍스트를 일정한 길이로 나눕니다. 문단 경계를 우선합니다."""
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("분할 크기는 중복 길이보다 커야 합니다.")
    if len(text) <= size:
        return [text] if text.strip() else []
    result = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # 문단/줄바꿈을 찾아 가급적 문장을 자르지 않습니다.
            cut = text.rfind("\n", start + size // 2, end)
            if cut > start:
                end = cut + 1
        part = text[start:end].strip()
        if part:
            result.append(part)
        if end == len(text):
            break
        start = max(start + 1, end - overlap)
    return result


def chunk_document(text, size=900, overlap=120):
    """Markdown 섹션 헤더를 포함하여 근거 문맥을 보존합니다."""
    chunks = []
    current_header = "회의록"
    buffer = []

    def flush():
        if not buffer:
            return
        body = "\n".join(buffer).strip()
        if body:
            prefix = current_header + "\n" if current_header != "회의록" else ""
            space = max(size - len(prefix), 200)
            for part in split_text(body, space, min(overlap, space - 1)):
                chunks.append((current_header, prefix + part))
        buffer.clear()

    for line in text.splitlines():
        # 제목은 문서 내 DEC/ACT 단위를 별도 청크로 유지하는 역할도 합니다.
        if re.match(r"^#{1,4}\s+", line):
            flush()
            current_header = line.lstrip("# ").strip()
        else:
            buffer.append(line)
    flush()
    return chunks


def file_key(filename):
    """같은 파일명으로 재등록하면 기존 데이터가 갱신됩니다."""
    return hashlib.sha256(filename.lower().encode("utf-8")).hexdigest()[:24]
