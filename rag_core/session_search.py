"""회의별 문서 인덱스. 화면 문서 ID와 페이지를 그대로 보존한다."""
import re
from . import config, documents, ollama_client


def make_chunks(docs):
    rows = []
    for doc in docs:
        for page, text in enumerate(doc['pages'], 1):
            for heading, chunk in documents.chunk_document(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP):
                # Chunk의 제목 접두사는 검색 문맥이며 인용문은 원문 본문만 사용한다.
                quote = chunk
                prefix = heading + '\n'
                if heading != '회의록' and chunk.startswith(prefix):
                    quote = chunk[len(prefix):]
                rows.append({'text': chunk, 'quote': quote, 'document_id': doc['id'], 'filename': doc['name'],
                             'page': page, 'heading': heading})
    return rows


class SessionSearch:
    def __init__(self, docs, replay=False):
        self.rows = make_chunks(docs)
        self.replay = replay
        self.db = None
        if not replay and self.rows:
            import chromadb
            self.client = chromadb.EphemeralClient()
            self.db = self.client.create_collection('session_notes', metadata={'hnsw:space': 'cosine'},
                                                    embedding_function=None)
            for start in range(0, len(self.rows), 64):
                batch = self.rows[start:start + 64]
                texts = [row['filename'] + '\n' + row['text'] for row in batch]
                self.db.add(ids=[str(start + i) for i in range(len(batch))],
                            embeddings=ollama_client.embed_texts(texts),
                            documents=[row['text'] for row in batch],
                            metadatas=[{k: v for k, v in row.items() if k != 'text'} for row in batch])

    def search(self, question):
        if not self.rows:
            return []
        if self.replay:
            # 모델 없는 연결 테스트 전용. 점수 0인 결과는 표시하지 않는다.
            words = set(re.findall(r'[\w]+', question))
            scored = []
            for row in self.rows:
                score = len(words.intersection(re.findall(r'[\w]+', row['text'])))
                if score:
                    scored.append((score, row))
            scored.sort(key=lambda item: item[0], reverse=True)
            return [row for score, row in scored[:config.TOP_K]]
        vector = ollama_client.embed_texts([question])[0]
        result = self.db.query(query_embeddings=[vector], n_results=min(config.TOP_K, len(self.rows)),
                               include=['documents', 'metadatas', 'distances'])
        return [{'text': text, **meta, 'distance': distance} for text, meta, distance in zip(
            result['documents'][0], result['metadatas'][0], result['distances'][0])]

    def answer(self, question, search_query=None):
        hits = self.search(search_query or question)
        if not hits:
            return '등록된 자료에서 검색 결과가 없습니다.', []
        if self.replay:
            return '재생 모드: 실제 AI 답변이 아닌 키워드 검색 결과입니다.', hits
        blocks = []
        used = []
        for hit in hits:
            block = f"[자료 {len(used)+1}] {hit['filename']} / {hit['page']}쪽·구역\n{hit['text']}"
            if sum(len(x) for x in blocks) + len(block) > config.MAX_CONTEXT_CHARS:
                break
            blocks.append(block)
            used.append(hit)
        if not used:
            return '검색 문맥이 너무 깁니다.', []
        return ollama_client.ask_model(question, '\n\n'.join(blocks)), used


def evidence_cards(event, answer, hits, replay=False):
    """실제 검색 원문만 인용한다. LLM 판단은 검토 의견이지 확정 사실이 아니다."""
    transcript = event['transcript']
    # 모델이 인용한 자료만 카드 생성. 재생은 키워드 후보임을 명시.
    numbers = set(int(n) for n in re.findall(r'\[자료\s*(\d+)\]', answer))
    cards = []
    for i, hit in enumerate(hits, 1):
        if not replay and i not in numbers:
            continue
        cards.append({'session_id': event['session_id'], 'id': f"{transcript['id']}:rag:{i}",
                      'utterance_id': transcript['id'], 'topic': hit['heading'],
                      'question': transcript['text'], 'reason': '재생 검색 후보 (모델 미사용)' if replay else 'AI 검토 의견 — 원문 확인 필요',
                      'existing_label': '과거 자료', 'existing_value': hit['filename'],
                      'current_label': '현재 발언 / 검토', 'current_value': answer,
                      'quote': hit.get('quote', hit['text']), 'document_id': hit['document_id'], 'page': hit['page']})
    return cards
