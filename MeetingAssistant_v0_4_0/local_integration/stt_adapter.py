"""STT 원본 이벤트를 UI 표시용으로 변환함. 팀 STT 코드는 수정하지 않음."""

from copy import deepcopy
import math


def overlap_ratio(start, end, other_start, other_end):
    # 초안 구간 중 확정 구간과 겹치는 비율을 계산함.
    if end <= start:
        return float(other_start <= start <= other_end)
    return max(0, min(end, other_end) - max(start, other_start)) / (end - start)


class STTAdapter:
    def __init__(self, session_id):
        # 소스별 ID·초안 구간·확정 구간·중복 검사용 상태를 초기화함.
        self.session_id = session_id
        self.drafts = {}
        self.finals = {}

    def convert(self, event):
        # ms·정본 ID·초안 대체 정보를 해석해 표시·삭제·분석 입력을 반환함.
        result = {"transcript": None, "remove": [], "final": None}
        if event.get("meeting_id") != self.session_id:
            return result
        kind, source = event.get("type"), event.get("source")
        if kind not in ("partial", "draft", "final", "drop", "unconfirmed"):
            return result
        if source not in ("sherpa", "whisper") or "utterance_id" not in event:
            raise ValueError("STT source 또는 utterance_id를 확인하세요.")
        uid = f"{source}:{event['utterance_id']}"
        if kind == "drop":
            self.drafts.pop(uid, None)
            result["remove"] = [uid]
            return result
        start, end = event.get("start_ms"), event.get("end_ms")
        if (type(start) not in (int, float) or type(end) not in (int, float)
                or not math.isfinite(start) or not math.isfinite(end)
                or not 0 <= start <= end):
            raise ValueError("STT start_ms/end_ms 범위를 확인하세요.")
        text = event.get("text")
        if not isinstance(text, str) or not text.strip():
            return result
        final = kind == "final" and source == "whisper"
        if kind == "final" and not final:
            raise ValueError("정본 final은 whisper source를 사용해야 합니다.")
        data = {
            "session_id": self.session_id, "id": uid,
            "start_seconds": start / 1000, "end_seconds": end / 1000,
            "speaker": event.get("speaker") or "", "text": text,
            "is_final": final, "stt_state": kind,
        }
        if final:
            previous = self.finals.get(uid)
            if previous and previous["raw"] == event:
                return result
            # 동일 정본의 나중 수정은 UI에 반영하되 중복 분석 여부를 외부에서 구분함.
            result["revised"] = previous is not None
            self.finals[uid] = {"raw": deepcopy(event), "interval": (start, end)}
            supersedes = {f"sherpa:{i}" for i in event.get("supersedes", [])}
            supersedes.update(key for key, interval in self.drafts.items()
                              if overlap_ratio(*interval, start, end) >= 0.5)
            for key in supersedes:
                self.drafts.pop(key, None)
            result["remove"] = sorted(supersedes)
            result["final"] = deepcopy(data)
        elif source == "sherpa":
            # 정본보다 늦게 도착한 partial도 다시 화면에 남지 않도록 제외함.
            if any(overlap_ratio(start, end, *item["interval"]) >= 0.5
                   for item in self.finals.values()):
                self.drafts.pop(uid, None)
                result["remove"] = [uid]
                return result
            self.drafts[uid] = (start, end)
        result["transcript"] = data
        return result
