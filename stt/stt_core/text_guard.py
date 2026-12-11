"""Whisper 출력 후처리: 환각/용어집 복사/반복 루프/깨진 글자 걸러내기 + 치환 사전"""

import re
import zlib
from typing import Optional

# Whisper가 무음/소음에서 자주 만들어 내는 문구 (짧은 발화일 때만 버림)
HALLUCINATIONS = [
    "시청해 주셔서 감사합니다",
    "시청해주셔서 감사합니다",
    "구독과 좋아요",
    "구독 부탁",
    "좋아요",
    "알림 설정",
    "자막 제공",
    "다음 영상에서 만나요",
    "MBC 뉴스",
    "MBC뉴스",
    "KBS 뉴스",
    "SBS 뉴스",
]

_NORM = re.compile(r"[\s.,!?·…~'\"“”‘’()\[\]\-_/:;、]")


def _norm(t: str) -> str:
    return _NORM.sub("", t)


def load_replacements(path: str) -> tuple:
    """치환 사전 파일: 한 줄에 `틀린표기 = 올바른표기` (구분자는 =, ->, =>, 탭). #으로 시작하면 주석"""
    pairs = []
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for sep in ("=>", "->", "=", "\t"):
            if sep in line:
                a, b = line.split(sep, 1)
                if a.strip():
                    pairs.append((a.strip(), b.strip()))
                break
    return tuple(pairs)


class TextGuard:
    """Whisper 출력 후처리: 소음에서 생긴 문장(환각, 용어집 복사, 반복 루프, 깨진 글자)을 걸러 내고 치환 사전을 적용한다.

    용어집(initial_prompt)을 쓰면 소음/무음 구간에서 모델이 프롬프트를 그대로 복사해 내는 일이 있다.
    용어집 단어가 여러 개 들어 있고 다른 글자는 거의 없는 문장은 복사로 보고 버린다.
    ※ 용어집은 '단어 나열' 형태일 때 이 보호가 안전하다 (문장형 용어집은 실제 발화와 같아질 수 있음).
    """

    HALLU_SLACK = 12  # 환각 문구 길이 + 이만큼보다 짧은 문장일 때만 환각으로 판단
    ECHO_MAX_REST = 0.25  # 용어집 단어를 빼고 남는 글자 비율이 이 이하이면 복사로 판단
    ECHO_FRAGMENT = 12  # 용어집의 일부를 이 글자 수 이상 그대로 베낀 경우도 복사로 판단
    REPEAT_RATIO = 2.4  # 압축률이 이 이상이면 반복 루프 (Whisper 기본 기준값)

    def __init__(self, glossary: str = "", replacements=()):
        self.g_norm = _norm(glossary)
        words = {_norm(t) for t in re.split(r"[\s,.;·/、]+", glossary)}
        self.terms = sorted((w for w in words if len(w) >= 2), key=len, reverse=True)
        self.need = max(
            3, min(4, len(self.terms))
        )  # 이 개수 이상 들어 있어야 복사로 판단
        self.replacements = sorted(replacements, key=lambda p: len(p[0]), reverse=True)

    def is_junk(self, text: str) -> Optional[str]:
        """버려야 하면 사유를, 아니면 None"""
        t = text.strip()
        for h in HALLUCINATIONS:
            if h in t and len(t) < len(h) + self.HALLU_SLACK:
                return "환각 문구"
        bad = sum(1 for c in t if "぀" <= c <= "ヿ" or c == "�")
        if bad and bad / len(t) > 0.15:
            return "깨진 문자"
        b = t.encode("utf-8")
        if len(b) >= 60 and len(b) / len(zlib.compress(b)) > self.REPEAT_RATIO:
            return "반복 루프"
        n = _norm(t)
        if self.terms and n:
            found = [w for w in self.terms if w in n]
            rest = n
            for w in found:
                rest = rest.replace(w, "")
            if len(found) >= self.need and len(rest) <= self.ECHO_MAX_REST * len(n):
                return "용어집 복사"
            if len(n) >= self.ECHO_FRAGMENT and n in self.g_norm:
                return "용어집 복사"
        return None

    def fix(self, text: str) -> str:
        for a, b in self.replacements:
            text = text.replace(a, b)
        return text
