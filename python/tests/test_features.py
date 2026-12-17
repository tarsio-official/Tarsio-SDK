"""Offline tests for the world-frame helpers, coordinate transforms, and the delivery policy
(SubscriptionConfig). No hardware: the scripted device from test_sdk drives the live paths. (Recording has its own
tests in test_sdk.)"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tarsio  # noqa: E402
from tarsio import transforms as tf  # noqa: E402
from tarsio._math import qmul, qrotate  # noqa: E402
from tarsio.hand import _Cb, _Sub  # noqa: E402
from tarsio.types import Finger, Frame, HandOrientation, SubscriptionConfig  # noqa: E402
from test_sdk import ScriptedHand  # noqa: E402


def _rot_z(deg):
    a = math.radians(deg)
    return (math.cos(a / 2), 0.0, 0.0, math.sin(a / 2))


def _finger(name, pos, tracked=True):
    return Finger(name=name, number=1, position=pos, quaternion=(1.0, 0.0, 0.0, 0.0), tracked=tracked,
                  fused=True, calibrated=True, signal=True, metal=False, held=False, no_imu=False)


def _frame(orientation, pos=(0.04, 0.0, 0.05), tracked=True):
    return Frame(counter=1, device_time_us=0, host_time=0.0, valid=True,
                 fingers={"index": _finger("index", pos, tracked)},
                 hand=HandOrientation(orientation=orientation))


class WorldFrameTest(unittest.TestCase):
    def test_world_position_identity(self):
        f = _frame((1.0, 0.0, 0.0, 0.0), pos=(0.04, 0.0, 0.05))
        self.assertEqual(tuple(round(c, 6) for c in f.world_position("index")), (0.04, 0.0, 0.05))

    def test_world_position_rotated_90_about_z(self):
        f = _frame(_rot_z(90), pos=(0.04, 0.0, 0.05))        # +x -> +y under a +90 deg z turn
        wp = f.world_position("index")
        self.assertAlmostEqual(wp[0], 0.0, places=6)
        self.assertAlmostEqual(wp[1], 0.04, places=6)
        self.assertAlmostEqual(wp[2], 0.05, places=6)

    def test_world_position_none_when_untracked_or_no_orientation(self):
        self.assertIsNone(_frame(_rot_z(10), tracked=False).world_position("index"))
        self.assertIsNone(_frame(None).world_position("index"))

    def test_world_quaternion_and_positions_map(self):
        f = _frame(_rot_z(90))
        self.assertEqual(f.world_quaternion("index"), qmul(_rot_z(90), (1.0, 0.0, 0.0, 0.0)))
        self.assertEqual(set(f.world_positions()), {"index"})


class TransformsTest(unittest.TestCase):
    def test_euler_round_trip(self):
        for roll, pitch, yaw in [(0, 0, 0), (10, -20, 35), (-90, 0, 170), (45, 44, -44)]:
            q = tf.from_euler(roll, pitch, yaw)
            r2, p2, y2 = tf.to_euler(q)
            back = tf.from_euler(r2, p2, y2)
            # compare quaternions (euler angles aren't unique), allow q ~ -q
            d = abs(sum(a * b for a, b in zip(q, back)))
            self.assertAlmostEqual(d, 1.0, places=5, msg=(roll, pitch, yaw))

    def test_axis_angle_round_trip(self):
        q = tf.from_axis_angle((0.0, 0.0, 1.0), 90)
        axis, ang = tf.to_axis_angle(q)
        self.assertAlmostEqual(ang, 90.0, places=4)
        self.assertAlmostEqual(axis[2], 1.0, places=5)
        self.assertEqual(tf.to_axis_angle((1.0, 0.0, 0.0, 0.0))[1], 0.0)   # no rotation

    def test_transform_apply_then_inverse(self):
        t = tf.Transform.from_axis_angle((0, 0, 1), 90, translation=(1.0, 2.0, 3.0))
        p = (0.04, 0.0, 0.05)
        moved = t.apply(p)
        self.assertAlmostEqual(moved[0], 1.0, places=6)      # 0.04 along +x -> +y, plus translation
        self.assertAlmostEqual(moved[1], 2.04, places=6)
        self.assertAlmostEqual(moved[2], 3.05, places=6)
        back = t.inverse().apply(moved)
        self.assertTrue(all(abs(a - b) < 1e-6 for a, b in zip(back, p)))

    def test_transform_then_composes_in_order(self):
        a = tf.Transform(translation=(1.0, 0.0, 0.0))
        b = tf.Transform.from_axis_angle((0, 0, 1), 90)
        chained = a.then(b)                                   # translate +x, then rotate 90 about z
        out = chained.apply((0.0, 0.0, 0.0))
        self.assertAlmostEqual(out[0], 0.0, places=6)
        self.assertAlmostEqual(out[1], 1.0, places=6)

    def test_rotate_matches_math(self):
        q = _rot_z(90)
        self.assertEqual(tf.rotate(q, (1.0, 0.0, 0.0)), qrotate(q, (1.0, 0.0, 0.0)))


class DeliveryPolicyTest(unittest.TestCase):
    def test_latest_has_capacity_one(self):
        self.assertEqual(_Sub(SubscriptionConfig.latest()).q.maxsize, 1)
        self.assertEqual(_Sub(SubscriptionConfig.fifo(50)).q.maxsize, 50)

    def test_rate_cap_gating(self):
        sub = _Sub(SubscriptionConfig(max_rate_hz=10.0))     # one every 0.1 s
        self.assertTrue(sub.wants(0.0))
        self.assertFalse(sub.wants(0.05))
        self.assertTrue(sub.wants(0.10))
        self.assertFalse(sub.wants(0.11))
        self.assertTrue(sub.wants(0.25))

    def test_no_cap_passes_everything(self):
        sub = _Sub(SubscriptionConfig.fifo())
        self.assertTrue(all(sub.wants(t) for t in (0.0, 0.0, 0.0, 0.001)))

    def test_callback_cap(self):
        cb = _Cb(lambda f: None, SubscriptionConfig(max_rate_hz=5.0))
        self.assertTrue(cb.wants(0.0))
        self.assertFalse(cb.wants(0.1))
        self.assertTrue(cb.wants(0.2))
        self.assertTrue(_Cb(lambda f: None, None).wants(0.0))   # no config: every frame

    def test_frames_accepts_config_end_to_end(self):
        with tarsio.Hand(ScriptedHand(), port="sim") as dev:
            got = list(dev.frames(count=5, config=SubscriptionConfig.fifo(10)))
            self.assertEqual(len(got), 5)


if __name__ == "__main__":
    unittest.main()
