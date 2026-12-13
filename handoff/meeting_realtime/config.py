"""Configuration, decision criteria, and conditional context helpers."""

from pathlib import Path
from typing import Dict, Sequence, Tuple

_HANDOFF_DIR = Path(__file__).resolve().parent.parent
_LOCAL_MODEL = _HANDOFF_DIR / "models" / "embeddinggemma-2-text-270m.litertlm"
_PARENT_MODEL = _HANDOFF_DIR.parent / "models" / "embeddinggemma-2-text-270m.litertlm"

DEFAULT_MODEL_PATH: Path = (
    _LOCAL_MODEL if _LOCAL_MODEL.exists() or not _PARENT_MODEL.exists() else _PARENT_MODEL
)

# Tuned defaults based on Korean meeting benchmark results
DEFAULT_B3_THRESHOLD = 0.40
AUTO_GRAY_ZONE_LOW = 0.30
CONTEXT_WINDOW = 3

# Pronouns / anaphora that usually depend on preceding turns
CONTEXT_TRIGGER_KEYWORDS: Tuple[str, ...] = (
    "그건",
    "그거",
    "그걸",
    "그게",
    "이건",
    "이거",
    "저건",
    "아까",
    "방금",
    "저번",
    "그때",
    "그렇게",
    "그 방식",
    "그 일정",
    "그 안건",
)

# Short acknowledgement starters that should not trigger unnecessary C1 expansion
ACK_SKIP_HINTS: Tuple[str, ...] = (
    "네",
    "예",
    "알겠습니다",
    "알겠어요",
    "좋습니다",
    "좋아요",
    "그렇군요",
    "맞아요",
    "확인했습니다",
    "감사합니다",
)

TASK_B3_CONDITIONS: Dict[str, Dict[str, str]] = {
    "ko": {
        "ref_past_decision": "과거 회의에서 합의되거나 확정된 결정 사항을 참조하거나 묻는 발언이다.",
        "change_plan": "기존에 정해진 계획, 일정, 방식 또는 결정을 수정·변경하려는 발언이다.",
        "check_doc_or_meeting": "과거 회의록이나 내부 문서, 보고서 자료를 찾아 확인해야 하는 발언이다.",
        "verify_fact_or_number": "언급된 수치, 예산, 일정, 사실관계에 대한 검증이나 비교가 필요한 발언이다.",
        "confirm_new_decision": "새로운 결정 사항이나 일정을 최종적으로 확정하거나 합의하는 발언이다.",
    },
    "en": {
        "ref_past_decision": "The utterance refers to or asks about a previously agreed or finalized decision.",
        "change_plan": "The utterance proposes modifying, rescheduling, or changing an existing plan or decision.",
        "check_doc_or_meeting": "The utterance requires checking past meeting notes, internal documents, or reports.",
        "verify_fact_or_number": "The utterance contains figures, facts, or claims that need verification or cross-checking.",
        "confirm_new_decision": "The utterance finalizes or confirms a new decision.",
    },
}

TASK_A_CRITERIA: Dict[str, Dict[str, str]] = {
    "ko": {
        "SMALL_TALK": "인사, 날씨, 안부, 농담 등 회의 본론과 무관한 가벼운 잡담",
        "ACKNOWLEDGEMENT": "네, 알겠습니다, 좋습니다, 확인했습니다 같은 단순 맞장구 및 수신 확인",
        "INFORMATION": "현재 진행률, 수치, 작업 현황 등 일반적인 정보 전달 및 사실 설명",
        "QUESTION": "과거 결정, 예산, 일정, 문서 내용 또는 현황에 대한 질문 및 정보 요청",
        "PROPOSAL": "새로운 일정, 진행 방식, 대안 등 향후 계획에 대한 의견 및 제안",
        "DECISION": "회의에서 새로운 사항이나 일정, 방식을 최종적으로 결정하고 확정하는 의사 표현",
        "CHANGE": "기존에 합의되거나 정해진 계획, 일정, 정책, 결정을 수정하거나 번복·변경하려는 발언",
        "REFERENCE": "과거 회의 내용, 내부 문서, 보고서 수치, 기존에 결정한 사항을 언급하거나 참조하는 발언",
        "OTHER": "회의 시작/종료 멘트, 단순 추임새 등 위 분류에 해당하지 않는 기타 발언",
    },
    "en": {
        "SMALL_TALK": "Greetings, weather, casual chitchat unrelated to meeting topics",
        "ACKNOWLEDGEMENT": "Simple acknowledgements, brief agreements, or confirmations like okay or understood",
        "INFORMATION": "General status updates, progress reports, or factual information sharing",
        "QUESTION": "Questions or requests for information about past decisions, schedules, budgets, or status",
        "PROPOSAL": "Suggestions or proposals for future plans, schedules, or approaches",
        "DECISION": "Finalizing or confirming a new decision, schedule, or action item",
        "CHANGE": "Modifying, rescheduling, or overturning an existing plan, schedule, or prior decision",
        "REFERENCE": "Referring to or citing past meetings, internal documents, reports, or previous decisions",
        "OTHER": "Miscellaneous utterances such as meeting opening/closing remarks not covered above",
    },
}

TASK_A_INSTRUCTIONS: Dict[str, str] = {
    "ko": "다음 회의 발언의 성격을 가장 잘 나타내는 분류를 하나 선택하세요.",
    "en": "Classify the intent of the current meeting utterance.",
}


def format_context(current_text: str, prev_texts: Sequence[str], lang: str = "ko") -> str:
    """Combine recent preceding utterances (reference only) with the target utterance."""
    recent = [t.strip() for t in prev_texts if t and t.strip()][-CONTEXT_WINDOW:]
    if not recent:
        return current_text

    history_lines = "\n".join(f"- {t}" for t in recent)
    if lang == "en":
        return (
            "[Previous Context (Reference Only)]\n"
            f"{history_lines}\n\n"
            "[Current Utterance (Target)]\n"
            f"{current_text}"
        )
    return (
        "[이전 발언 맥락 (참고용)]\n"
        f"{history_lines}\n\n"
        "[현재 발언 (판단 대상)]\n"
        f"{current_text}"
    )


def has_context_trigger(text: str) -> bool:
    """Return True if the text contains anaphora/deictic expressions needing prior turns."""
    return any(kw in text for kw in CONTEXT_TRIGGER_KEYWORDS)


def looks_like_pure_ack(text: str) -> bool:
    """Heuristic to avoid expanding short pure acknowledgements with previous turns."""
    stripped = text.strip().rstrip(".!?,~")
    if len(stripped) > 22:
        return False
    return any(stripped.startswith(hint) for hint in ACK_SKIP_HINTS)
