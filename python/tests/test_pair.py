"""Offline tests for the two-hand session (HandPair), the shared clock (ClockSync / sync), and aligned both-hand
recording. No hardware: two scripted devices (a left-fw and a right-fw one) stand in for the devices."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tarsio  # noqa: E402
from tarsio.pair import HandPair, PairFrame  # noqa: E402
from tarsio.sync import ClockSync  # noqa: E402
from test_sdk import ScriptedHand  # noqa: E402

LEFT_FW = (2 << 24) | 0x000100
RIGHT_FW = 0x000100


def _pair():
    left = tarsio.Hand(ScriptedHand(fw=LEFT_FW), port="simL")
    right = tarsio.Hand(ScriptedHand(fw=RIGHT_FW), port="simR")
    return HandPair(left, right)


class HandPairTest(unittest.TestCase):
    def test_hands_map_and_sides(self):
        p = _pair()
        try:
            self.assertEqual(set(p.hands), {"left", "right"})
            self.assertEqual(p.left.info.hand, "left")
            self.assertEqual(p.right.info.hand, "right")
        finally:
            p.close()

    def test_frames_yield_aligned_pairs(self):
        p = _pair()
        try:
            pairs = list(p.frames(count=20))
            self.assertEqual(len(pairs), 20)
            full = [pf for pf in pairs if pf.both]
            self.assertTrue(len(full) >= 10)              # both hands present in most pairs
            last = full[-1]
            self.assertIsInstance(last, PairFrame)
            self.assertIsNotNone(last.skew_s)
            self.assertEqual(last["left"], last.left)
            # time_s increases along the session
            times = [pf.time_s for pf in pairs]
            self.assertTrue(all(b >= a for a, b in zip(times, times[1:])))
            self.assertGreaterEqual(times[0], 0.0)
        finally:
            p.close()

    def test_latest_pair(self):
        p = _pair()
        try:
            list(p.frames(count=5))                        # let both stream
            pf = p.latest()
            self.assertTrue(pf.both)
        finally:
            p.close()

    def test_require_both_only_one(self):
        # HandPair tolerates a missing side (connect_both's require_both=False path)
        left = tarsio.Hand(ScriptedHand(fw=LEFT_FW), port="simL")
        p = HandPair(left, None)
        try:
            self.assertEqual(set(p.hands), {"left"})
            pf = next(iter(p.frames(count=3)))
            self.assertIsNone(pf.right)
            self.assertIsNone(pf.skew_s)
        finally:
            p.close()

    def test_rezero_both(self):
        p = _pair()
        try:
            zeros = p.rezero(hold_s=0.3)
            self.assertEqual(set(zeros), {"left", "right"})
        finally:
            p.close()


class ClockSyncTest(unittest.TestCase):
    def test_offset_and_global_time(self):
        clk = ClockSync(epoch=0.0)
        # a device whose clock is 100 s behind host: host_time = device_s + 100
        class F:
            def __init__(self, us, host):
                self.device_time_us, self.host_time = us, host
        for k in range(50):
            clk.observe("a", F(k * 4200, 100.0 + k * 0.0042))
        self.assertAlmostEqual(clk.offset("a"), 100.0, places=2)
        dev = clk.global_time("a", F(50 * 4200, 999.0))
        self.assertAlmostEqual(dev, 100.0 + 50 * 0.0042, places=3)   # from the device clock + offset, not host 999

    def test_skew_between_two(self):
        clk = ClockSync(epoch=0.0)
        class F:
            def __init__(self, us, host):
                self.device_time_us, self.host_time = us, host
        for k in range(30):
            clk.observe("a", F(k * 4200, 10.0 + k * 0.0042))
            clk.observe("b", F(k * 4200, 10.5 + k * 0.0042))       # b's clock sits 0.5 s later
        self.assertAlmostEqual(clk.skew("a", "b"), -0.5, places=2)

    def test_sync_builds_from_hands(self):
        left = tarsio.Hand(ScriptedHand(fw=LEFT_FW), port="simL")
        right = tarsio.Hand(ScriptedHand(fw=RIGHT_FW), port="simR")
        try:
            clk = tarsio.sync([left, right], seconds=0.3)
            self.assertEqual(set(clk.seen()), {"left", "right"})
            self.assertIsNotNone(clk.offset("left"))
        finally:
            left.close()
            right.close()


class AlignedRecordingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_pair_record_two_aligned_files(self):
        p = _pair()
        try:
            metas = p.record(self.base / "session.csv", count=15)
        finally:
            p.close()
        self.assertEqual(set(metas), {"left", "right"})
        self.assertTrue((self.base / "session_left.csv").exists())
        self.assertTrue((self.base / "session_right.csv").exists())
        # the two files share one clock: their start_unix is the same (one epoch)
        self.assertAlmostEqual(metas["left"]["start_unix"], metas["right"]["start_unix"], places=2)
        fl = tarsio.read(self.base / "session_left.csv")
        fr = tarsio.read(self.base / "session_right.csv")
        self.assertEqual(fl.hand, "left")
        self.assertEqual(fr.hand, "right")
        self.assertGreater(len(fl), 0)
        self.assertGreater(len(fr), 0)
        # both files' first frames start near the same session time (one timeline), not each from its own zero
        self.assertAlmostEqual(fl[0].time_s, fr[0].time_s, delta=0.5)

    def test_module_start_recording_shares_clock(self):
        left = tarsio.Hand(ScriptedHand(fw=LEFT_FW), port="simL")
        right = tarsio.Hand(ScriptedHand(fw=RIGHT_FW), port="simR")
        try:
            recs = tarsio.start_recording([left, right], self.base / "s.csv", count=12)
            recs.wait(timeout=5)
            out = recs.stop()
        finally:
            left.close()
            right.close()
        self.assertAlmostEqual(out["left"]["start_unix"], out["right"]["start_unix"], places=2)


class CombinedRecordingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_combined_single_file_round_trip(self):
        p = _pair()
        try:
            meta = p.record(self.base / "episode.jsonl", combined=True, count=15)
        finally:
            p.close()
        self.assertEqual(meta["schema"], "tarsio-frames-combined")
        self.assertEqual(set(meta["devices"]), {"left", "right"})
        self.assertTrue((self.base / "episode.jsonl").exists())
        self.assertTrue((self.base / "episode.jsonl.meta.json").exists())
        self.assertFalse((self.base / "episode_left.jsonl").exists())      # ONE file, not per-hand
        cf = tarsio.read_combined(self.base / "episode.jsonl")
        self.assertEqual(len(cf), 15)
        full = [pf for pf in cf if pf.both]
        self.assertTrue(len(full) >= 8)
        pf = full[-1]
        self.assertAlmostEqual(pf.left.fingers["index"].position[0], 0.03, places=5)    # the left hand's index slot
        self.assertAlmostEqual(pf.right.fingers["index"].position[0], 0.0, places=5)    # the right hand's
        self.assertEqual(pf.left.fingers["index"].number, 2)
        self.assertIsNotNone(pf.time_s)
        times = [x.time_s for x in cf]
        self.assertTrue(all(b >= a for a, b in zip(times, times[1:])))     # one shared, increasing timeline

    def test_combined_requires_jsonl(self):
        p = _pair()
        try:
            with self.assertRaises(ValueError):
                p.record(self.base / "episode.csv", combined=True, count=5)
        finally:
            p.close()


if __name__ == "__main__":
    unittest.main()
