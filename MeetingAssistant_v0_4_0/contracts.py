"""전사/RAG -> UI 데이터 규격과 런타임 입력 검증. 외부 모델 의존성 없음."""

import math
from typing import TypedDict


class TranscriptOptional(TypedDict, total=False):
    speaker: str
    session_id: str


class Transcript(TranscriptOptional):
    id: str
    start_seconds: float
    text: str
    is_final: bool


class CardOptional(TypedDict, total=False):
    session_id: str


class EvidenceCardData(CardOptional):
    id: str
    utterance_id: str
    topic: str
    question: str
    reason: str
    existing_label: str
    existing_value: str
    current_label: str
    current_value: str
    quote: str
    document_id: str
    page: int


def _strings(data, keys):
    # 필수 문자열과 선택 회의 ID의 형식을 검사함.
    if not isinstance(data, dict):
        raise ValueError("결과는 dict 형식이어야 합니다.")
    for key in keys:
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"{key}: 비어 있지 않은 문자열이 필요합니다.")
    if "session_id" in data:
        if not isinstance(data["session_id"], str) or not data["session_id"].strip():
            raise ValueError("session_id: 비어 있지 않은 문자열이 필요합니다.")


def validate_transcript(data):
    # 전사 결과의 필수 필드·시간·확정 여부를 검사함.
    _strings(data, ("id", "text"))
    seconds = data.get("start_seconds")
    if (type(seconds) not in (int, float) or not math.isfinite(seconds)
            or seconds < 0):
        raise ValueError("start_seconds: 0 이상의 유한한 초 값이 필요합니다.")
    if type(data.get("is_final")) is not bool:
        raise ValueError("is_final: True 또는 False가 필요합니다.")
    if "speaker" in data and not isinstance(data["speaker"], str):
        raise ValueError("speaker: 문자열이 필요합니다.")


def validate_card(data):
    # 카드 결과의 필수 문자열과 페이지 번호 형식을 검사함.
    _strings(data, ("id", "utterance_id", "topic", "question", "reason",
                    "existing_label", "existing_value", "current_label",
                    "current_value", "quote", "document_id"))
    if type(data.get("page")) is not int or data["page"] < 1:
        raise ValueError("page: 1부터 시작하는 정수 페이지/구역 번호가 필요합니다.")
