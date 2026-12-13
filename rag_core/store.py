"""ChromaDB 문서 저장 및 검색 모듈."""
from . import config


def collection():
    import chromadb
    config.DB_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(config.DB_DIR))
    return client.get_or_create_collection(config.COLLECTION_NAME)


def replace_document(doc_id, filename, date, chunks, vectors):
    """같은 이름의 이전 회의록을 삭제하고 새 내용을 등록합니다."""
    if len(chunks) != len(vectors):
        raise ValueError("청크 수와 임베딩 수가 다릅니다.")
    if not chunks:
        raise ValueError("내용이 없는 회의록입니다.")
    db = collection()
    db.delete(where={"doc_id": doc_id})
    db.upsert(
        ids=[f"{doc_id}-{i}" for i in range(len(chunks))],
        documents=[part for heading, part in chunks],
        embeddings=vectors,
        metadatas=[{
            "doc_id": doc_id,
            "filename": filename,
            "date": date,
            "heading": heading,
            "part": i + 1,
        } for i, (heading, part) in enumerate(chunks)],
    )
    return len(chunks)


def list_documents():
    result = collection().get(include=["metadatas"])
    found = {}
    for item in result["metadatas"]:
        found[item["doc_id"]] = {
            "id": item["doc_id"], "filename": item["filename"], "date": item["date"]
        }
    return sorted(found.values(), key=lambda x: x["filename"])


def delete_document(doc_id):
    collection().delete(where={"doc_id": doc_id})


def search(query_vector, doc_id=None, limit=5):
    db = collection()
    if db.count() == 0:
        return []
    arguments = {
        "query_embeddings": [query_vector],
        "n_results": min(limit, db.count()),
        "include": ["documents", "metadatas", "distances"],
    }
    if doc_id:
        arguments["where"] = {"doc_id": doc_id}
    results = db.query(**arguments)
    hits = []
    for document, meta, distance in zip(
        results["documents"][0], results["metadatas"][0], results["distances"][0]
    ):
        hits.append({"text": document, "meta": meta, "distance": distance})
    return hits
