import unittest

from fakes import collect, sh, wh
from stt_core import Reconciler, coverage


class CoverageTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(coverage(0, 10, [(0, 5)]), 0.5)
        self.assertEqual(coverage(0, 10, [(0, 5), (4, 8)]), 0.8)
        self.assertEqual(coverage(0, 10, [(20, 30)]), 0.0)
        self.assertEqual(coverage(5, 5, [(0, 10)]), 1.0)

    def test_overlapping_intervals_count_once(self):
        self.assertAlmostEqual(coverage(0, 1000, [(0, 300), (200, 600)]), 0.6)


class ReconcilerTest(unittest.TestCase):
    def test_supersede(self):
        ev, cb = collect()
        r = Reconciler("M", cb)
        r.on_sherpa(sh("partial", 1, 0, 1000))
        r.on_sherpa(sh("final", 1, 0, 3000))
        r.on_sherpa(sh("final", 2, 4000, 6000))
        r.on_whisper(wh(1, 100, 3100))
        f = [e for e in ev if e["type"] == "final"][0]
        self.assertEqual(f["supersedes"], [1])
        self.assertEqual((f["source"], f["meeting_id"]), ("whisper", "M"))
        self.assertIn(2, r.pending)
        self.assertNotIn(1, r.pending)

    def test_union_of_two_finals(self):
        ev, cb = collect()
        r = Reconciler("M", cb)
        r.on_sherpa(sh("final", 1, 0, 20000))  # 긴 초안 하나
        r.on_whisper(wh(1, 0, 8000))  # 40%만 덮음 → 아직 교체 안 됨
        self.assertTrue(r.pending)
        self.assertEqual([e for e in ev if e["type"] == "final"][0]["supersedes"], [])
        r.on_whisper(wh(2, 8000, 15000))  # 합치면 75% → 교체
        last = [e for e in ev if e["type"] == "final"][-1]
        self.assertEqual(last["supersedes"], [1])

    def test_late_draft_is_dropped(self):
        ev, cb = collect()
        r = Reconciler("M", cb)
        r.on_whisper(wh(1, 0, 15000))  # Whisper 강제 분할이 먼저 도착
        r.on_sherpa(sh("final", 1, 0, 20000))  # 뒤늦게 온 sherpa 초안(75% 겹침)
        self.assertEqual((ev[-1]["type"], ev[-1]["reason"]), ("drop", "superseded"))
        self.assertFalse(r.pending)

    def test_unconfirmed_by_progress(self):
        ev, cb = collect()
        r = Reconciler("M", cb)
        r.on_sherpa(sh("final", 1, 1000, 3000, "잡음"))
        r.on_whisper_progress(2000)  # 아직 초안 끝(3000)+여유에 못 미침
        self.assertFalse([e for e in ev if e["type"] == "unconfirmed"])
        r.on_whisper_progress(4000)  # Whisper는 여기까지 처리했지만 확정 없음
        u = [e for e in ev if e["type"] == "unconfirmed"]
        self.assertEqual((len(u), u[0]["utterance_id"]), (1, 1))
        r.on_whisper_progress(9000)  # 중복 알림 없음
        self.assertEqual(len([e for e in ev if e["type"] == "unconfirmed"]), 1)
        self.assertEqual(r.n["unconfirmed"], 1)

    def test_unconfirmed_then_superseded(self):
        ev, cb = collect()
        r = Reconciler("M", cb)
        r.on_sherpa(sh("final", 1, 1000, 3000))
        r.on_whisper_progress(5000)  # 미확인 처리됨
        r.on_whisper(wh(1, 900, 3100))  # 그래도 뒤늦게 확정이 겹치면 교체
        self.assertEqual([e for e in ev if e["type"] == "final"][0]["supersedes"], [1])
        self.assertEqual((r.n["unconfirmed"], r.n["superseded"]), (0, 1))

    def test_whisper_only_and_finish(self):
        ev, cb = collect()
        r = Reconciler("M", cb)
        r.on_whisper(wh(1, 0, 2000))  # sherpa가 놓친 문장
        r.on_sherpa(sh("final", 1, 5000, 7000))
        r.finish()
        self.assertEqual(
            [e["type"] for e in ev if e["type"] == "unconfirmed"], ["unconfirmed"]
        )
        self.assertIn("초안이 없던 것 1건", r.report())

    def test_event_has_required_fields(self):
        ev, cb = collect()
        r = Reconciler("M", cb)
        r.on_sherpa(sh("partial", 1, 0, 500))
        r.on_whisper(wh(1, 0, 500))
        need = {
            "type",
            "source",
            "meeting_id",
            "utterance_id",
            "speaker",
            "start_ms",
            "end_ms",
            "text",
            "confidence",
        }
        for e in ev:
            self.assertTrue(need <= set(e), e)
            self.assertIsNone(e["speaker"])


if __name__ == "__main__":
    unittest.main()
