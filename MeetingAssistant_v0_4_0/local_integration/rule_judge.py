"""팀 판단 모델 설치가 어려울 때만 선택하는 간단한 규칙 기반 대안."""


def judge_text(transcript):
    text = transcript['text']
    conditions = {
        'ref_past_decision': ('지난', '저번', '이전', '과거'),
        'change_plan': ('변경', '바꾸', '수정', '연기'),
        'check_doc_or_meeting': ('회의록', '문서', '자료', '근거'),
        'verify_fact_or_number': ('언제', '누가', '왜', '얼마', '?', '%'),
        'confirm_new_decision': ('확정', '결정', '합의', '보류'),
    }
    triggered = []
    for condition, words in conditions.items():
        if any(word in text for word in words):
            triggered.append(condition)
    return {'text': text, 'should_analyze': bool(triggered),
            'decision': 'ANALYZE' if triggered else 'SKIP',
            'triggered_conditions': triggered, 'utterance_type': 'RULE',
            'mode': 'rules', 'chunk_id': transcript['id']}
