"""RAG 전용 프로세스. STT/판단과 독립적으로 JSONL 요청을 처리한다."""
import argparse
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import sys

os.environ["ANONYMIZED_TELEMETRY"] = "False"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rag_core.session_search import SessionSearch, evidence_cards


def emit(event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    engine = None
    for line in sys.stdin:
        request = json.loads(line)
        kind = request['type']
        session_id = request.get('session_id')
        try:
            if kind == 'init':
                with redirect_stdout(sys.stderr):
                    engine = SessionSearch(request['documents'], args.replay)
                emit({'type': 'ready', 'session_id': session_id})
                continue
            if kind == 'stop':
                break
            if engine is None:
                raise RuntimeError('문서 인덱스가 준비되지 않았습니다.')
            if kind == 'ask':
                question = request['question']
                search_query = question
            else:
                current = request['transcript']['text']
                previous = request.get('previous', [])
                search_query = current
                if previous:
                    search_query += '\n' + ' / '.join(previous)[-1200:]
                question = ('현재 발언과 과거 자료의 관련 결정, 제안, 변경 여부를 구분해 간결히 설명. '
                            '현재 발언 자체는 과거 회의록의 근거가 아니며, 불일치를 확정하지 말고 확인할 사항만 표시한다. '
                            '현재 발언: ' + current)
                if previous:
                    question += '\n직전 발언: ' + ' / '.join(previous)[-1200:]
            with redirect_stdout(sys.stderr):
                answer, hits = engine.answer(question, search_query)
            result = {'type': 'result', 'session_id': session_id, 'kind': kind,
                      'answer': answer, 'hits': hits, 'request_id': request.get('request_id')}
            if kind == 'evidence':
                result['transcript'] = request['transcript']
                result['cards'] = evidence_cards(request, answer, hits, args.replay)
            emit(result)
        except Exception as error:
            emit({'type': 'error', 'session_id': session_id, 'kind': kind, 'message': str(error),
                  'request_id': request.get('request_id')})


if __name__ == '__main__':
    main()
