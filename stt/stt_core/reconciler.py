"""두 엔진(sherpa 초안, Whisper 확정)의 결과를 하나의 이벤트 흐름으로 합친다"""

import threading
from typing import Callable


def coverage(start: int, end: int, intervals) -> float:
    """[start,end] 구간 중 intervals(합집합)가 덮는 비율 (0~1)"""
    if end <= start:  # 길이 0: 점이 어느 구간 안에 있으면 덮인 것으로
        return 1.0 if any(a <= start <= b for a, b in intervals) else 0.0
    dur = end - start
    cur, covered = start, 0
    for a, b in sorted(intervals):
        a, b = max(a, cur), min(b, end)
        if b > a:
            covered += b - a
            cur = b
    return covered / dur


class Reconciler:
    """두 엔진의 결과를 하나의 이벤트 흐름으로 합친다.

    - Whisper final 이 sherpa 초안 구간을 (시간 기준 50% 이상) 덮으면 그 초안은 final 에 의해 대체된다
    - 이때 final.supersedes 에 초안 ID가 들어간다.
    - Whisper가 확정하지 않은 구간의 초안은 unconfirmed 로 표시한다.
    - 두 엔진은 서로 다른 스레드에서 호출하므로 락으로 보호한다. on_event 는 빠르게 반환해야 한다.
    """

    def __init__(
        self,
        meeting_id: str,
        on_event: Callable[[dict], None],
        cover_thr: float = 0.5,
        margin_ms: int = 500,
    ):
        self.meeting_id, self.on_event = meeting_id, on_event
        self.cover_thr, self.margin_ms = cover_thr, margin_ms
        self.lock = threading.RLock()
        self.pending: dict = {}  # sherpa utterance_id -> Whisper 이전의 초안
        self.w_ints: list = []  # Whisper final 구간들
        self.s_ints: list = []  # sherpa 초안 구간들 (통계용)
        self.frontier = 0  # Whisper가 처리를 마친 시점(ms)
        self.n = {"draft": 0, "superseded": 0, "unconfirmed": 0, "final": 0}

    def _emit(self, typ, source, uid, s, e, text, conf, **extra):
        ev = {
            "type": typ,
            "source": source,
            "meeting_id": self.meeting_id,
            "utterance_id": uid,
            "speaker": None,
            "start_ms": int(s),
            "end_ms": int(e),
            "text": text,
            "confidence": conf,
        }
        ev.update(extra)
        self.on_event(ev)

    def _cov(self, d: dict) -> float:
        return coverage(d["start_ms"], d["end_ms"], self.w_ints)

    # sherpa 엔진
    def on_sherpa(self, ev: dict):
        with self.lock:
            uid, s, e = ev["utterance_id"], ev["start_ms"], ev["end_ms"]
            if ev["type"] == "partial":
                self._emit("partial", "sherpa", uid, s, e, ev["text"], None)
                return
            d = dict(ev, unconf=False)
            self.s_ints.append((s, e))
            self.n["draft"] += 1
            if self._cov(d) >= self.cover_thr:  # 이미 확정된 구간: 화면에서 지우는 초안
                self.n["superseded"] += 1
                self._emit(
                    "drop",
                    "sherpa",
                    uid,
                    s,
                    e,
                    ev["text"],
                    ev["confidence"],
                    reason="superseded",
                )
            else:
                self.pending[uid] = d
                self._emit("draft", "sherpa", uid, s, e, ev["text"], ev["confidence"])
            self._sweep()

    # Whisper 엔진
    def on_whisper(self, ev: dict):
        with self.lock:
            s, e = ev["start_ms"], ev["end_ms"]
            self.w_ints.append((s, e))
            self.n["final"] += 1
            sup = [
                uid for uid, d in self.pending.items() if self._cov(d) >= self.cover_thr
            ]
            for uid in sup:
                if self.pending.pop(uid)["unconf"]:
                    self.n["unconfirmed"] -= 1
            self.n["superseded"] += len(sup)
            self._emit(
                "final",
                "whisper",
                ev["utterance_id"],
                s,
                e,
                ev["text"],
                ev["confidence"],
                supersedes=sorted(sup),
            )
            self._sweep()

    def on_whisper_progress(self, end_ms: int):
        with self.lock:
            self.frontier = max(self.frontier, end_ms)
            self._sweep()

    def finish(self):
        """종료: Whisper 처리가 모두 끝났으므로 남은 초안은 전부 미확인"""
        with self.lock:
            self.frontier = float("inf")
            self._sweep()

    def _sweep(self):
        for uid, d in self.pending.items():
            if not d["unconf"] and d["end_ms"] <= self.frontier - self.margin_ms:
                d["unconf"] = True
                self.n["unconfirmed"] += 1
                self._emit(
                    "unconfirmed",
                    "sherpa",
                    uid,
                    d["start_ms"],
                    d["end_ms"],
                    d["text"],
                    d["confidence"],
                )

    def report(self) -> str:
        with self.lock:
            no_draft = sum(
                1
                for (a, b) in self.w_ints
                if not any(min(b, sb) - max(a, sa) > 0 for (sa, sb) in self.s_ints)
            )
            return (
                f"sherpa 초안 {self.n['draft']}건 → Whisper 확정으로 교체 {self.n['superseded']}건, "
                f"Whisper 미확인 {self.n['unconfirmed']}건 | "
                f"Whisper 확정 {self.n['final']}건 중 sherpa 초안이 없던 것 {no_draft}건"
            )
