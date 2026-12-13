"""실제 모델 없이 RAG 연결 규격과 API 호출을 점검한다."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rag_core.session_search import SessionSearch, evidence_cards, make_chunks
from rag_core import ollama_client

DOC = {'id': 'doc-a', 'name': '일정.md', 'pages': ['# 일정\n\n배포는 11월 25일 확정.', '# 변경\n\n11월 30일 변경 제안.']}
EVENT = {'session_id': 's', 'transcript': {'id': 'whisper:1', 'text': '배포 변경'}}


class RAGTest(unittest.TestCase):
    def test_page_and_literal_quote(self):
        rows = make_chunks([DOC])
        self.assertEqual([r['page'] for r in rows], [1, 2])
        for row in rows:
            self.assertIn(row['quote'], DOC['pages'][row['page']-1])

    def test_replay_no_match(self):
        engine = SessionSearch([DOC], replay=True)
        self.assertEqual(engine.search('완전히별개'), [])
        self.assertEqual(engine.search('배포는')[0]['document_id'], 'doc-a')

    def test_cards_cite_existing_only(self):
        rows = make_chunks([DOC])
        cards = evidence_cards(EVENT, '제안 [자료 2][자료 99]', rows)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]['page'], 2)
        self.assertEqual(cards[0]['quote'], rows[1]['quote'])
        self.assertEqual(evidence_cards(EVENT, '근거 없음', rows), [])

    def test_ollama_response_cleanup(self):
        response = Mock()
        response.json.return_value = {'message': {'thinking': 'ignored', 'content': 'internal</think>최종 답변'}}
        with patch.object(ollama_client.requests, 'post', return_value=response) as post:
            self.assertEqual(ollama_client.ask_model('질문', '자료'), '최종 답변')
            self.assertFalse(post.call_args.kwargs['json']['think'])

    def test_live_index_and_answer_with_fakes(self):
        fake_db = Mock()
        fake_db.query.return_value = {'documents': [['변경\n11월 30일 변경 제안.']],
                                      'metadatas': [[{'document_id': 'doc-a', 'filename': '일정.md', 'page': 2, 'heading': '변경', 'quote': '11월 30일 변경 제안.'}]],
                                      'distances': [[0.2]]}
        fake_chroma = Mock()
        fake_chroma.EphemeralClient.return_value.create_collection.return_value = fake_db
        with patch.dict(sys.modules, {'chromadb': fake_chroma}), patch.object(ollama_client, 'embed_texts', side_effect=lambda texts: [[1.0, 0.0] for _ in texts]), patch.object(ollama_client, 'ask_model', return_value='제안 [자료 1]') as ask:
            engine = SessionSearch([DOC])
            answer, hits = engine.answer('변경?')
            self.assertEqual(answer, '제안 [자료 1]')
            self.assertEqual(hits[0]['page'], 2)
            self.assertIn('11월 30일', ask.call_args.args[1])
            self.assertEqual(len(fake_db.add.call_args.kwargs['ids']), 2)

    def test_replay_subprocess(self):
        messages = [{'type': 'init', 'session_id': 's', 'documents': [DOC]},
                    {'type': 'evidence', **EVENT}, {'type': 'ask', 'session_id': 's', 'question': '변경'}, {'type': 'stop'}]
        proc = subprocess.run([sys.executable, str(ROOT/'MeetingAssistant_v0_4_0/local_integration/rag_worker.py'), '--replay'],
                              input=''.join(json.dumps(x, ensure_ascii=False)+'\n' for x in messages), text=True, encoding='utf-8', capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r['type'] for r in result], ['ready', 'result', 'result'])
        self.assertTrue(result[1]['cards'])
        self.assertIn('모델 미사용', result[1]['cards'][0]['reason'])
        self.assertEqual(result[2]['kind'], 'ask')

    def test_rules_worker(self):
        request = {'type': 'final', **EVENT, 'transcript': {'id': 'w', 'text': '일정 변경?', 'start_seconds': 1}}
        proc = subprocess.run([sys.executable, str(ROOT/'MeetingAssistant_v0_4_0/local_integration/analysis_worker.py'), '--rules'],
                              input=json.dumps(request)+'\n', text=True, capture_output=True, timeout=10)
        result = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(result[1]['judge']['should_analyze'])
        self.assertEqual(result[1]['embedding']['dim'], 0)


if __name__ == '__main__':
    unittest.main()
