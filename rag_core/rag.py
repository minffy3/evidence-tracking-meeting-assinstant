"""문서 등록과 질문 답변을 연결하는 핵심 로직."""
from pathlib import Path
from . import config, documents, ollama_client, store


def add_file(filename, data):
    if Path(filename).suffix.lower() not in documents.SUPPORTED:
        raise ValueError("지원하지 않는 파일 형식입니다.")
    if len(data) > config.MAX_FILE_MB * 1024 * 1024:
        raise ValueError(f"파일은 {config.MAX_FILE_MB}MB 이하만 지원합니다.")
    text = documents.read_document(filename, data).strip()
    if len(text) < 10:
        raise ValueError("텍스트가 너무 짧습니다. 스캔 PDF라면 텍스트 PDF로 변환하세요.")
    parts = documents.chunk_document(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    if not parts:
        raise ValueError("검색용 문단을 만들지 못했습니다.")
    vectors = ollama_client.embed_texts([part for heading, part in parts])
    doc_id = documents.file_key(filename)
    count = store.replace_document(doc_id, filename, documents.meeting_date(text), parts, vectors)
    # 메타데이터 조회/삭제에 원본 파일은 불필요하므로 PoC는 민감 원문을 별도 복사하지 않음.
    return count


def ask(question, doc_id=None):
    if not question.strip():
        return "질문을 입력해주세요.", []
    if not store.list_documents():
        return "먼저 회의록을 등록해주세요.", []
    vector = ollama_client.embed_texts([question])[0]
    hits = store.search(vector, doc_id, config.TOP_K)
    if not hits:
        return "검색 범위에 해당하는 회의록이 없습니다.", []
    context_parts = []
    used = []
    for hit in hits:
        source = hit["meta"]
        number = len(used) + 1
        block = (
            f"[자료 {number}] 회의록: {source['filename']} / "
            f"날짜: {source['date']} / 구역: {source['heading']}\n{hit['text']}"
        )
        if sum(len(x) for x in context_parts) + len(block) > config.MAX_CONTEXT_CHARS:
            break
        context_parts.append(block)
        used.append({"number": number, **hit})
    if not used:
        return "검색된 근거가 너무 길어 답변할 수 없습니다.", []
    answer = ollama_client.ask_model(question, "\n\n".join(context_parts))
    return answer, used
