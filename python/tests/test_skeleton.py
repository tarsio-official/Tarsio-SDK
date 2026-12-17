"""Offline tests for joint-angle emission (tarsio.skeleton). No hardware and no hand model: frames are built with joint
angles already on them (as a Tarsio Studio export carries them)."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tarsio  # noqa: E402
from tarsio import skeleton  # noqa: E402
from tarsio.types import Finger, Frame, HandOrientation  # noqa: E402

# joint angles (deg) per finger; matches tarsio.export.JOINTS order per finger.
ANGLES_DEG = {
    "thumb": {"abd": 10.0, "cmc": 20.0, "mcp": 30.0, "ip": 40.0},
    "index": {"abd": 5.0, "mcp": 45.0, "pip": 60.0, "dip": 15.0},
    "middle": {"abd": 0.0, "mcp": 50.0, "pip": 55.0, "dip": 20.0},
    "ring": {"abd": -5.0, "mcp": 40.0, "pip": 50.0, "dip": 18.0},
    "pinky": {"abd": -10.0, "mcp": 35.0, "pip": 45.0, "dip": 12.0},
}


def _finger(name, joints_deg=None):
    return Finger(name=name, number=1, position=(0.0, 0.0, 0.0), quaternion=(1.0, 0.0, 0.0, 0.0), tracked=True,
                  fused=True, calibrated=True, signal=True, metal=False, held=False, no_imu=False,
                  joints_deg=joints_deg)


def _frame(with_joints=True):
    fingers = {n: _finger(n, dict(ANGLES_DEG[n]) if with_joints else None) for n in ANGLES_DEG}
    return Frame(counter=1, device_time_us=0, host_time=0.0, valid=True, fingers=fingers,
                 hand=HandOrientation(orientation=(1.0, 0.0, 0.0, 0.0)))


class SkeletonTest(unittest.TestCase):
    def test_has_joints(self):
        self.assertTrue(skeleton.has_joints(_frame(True)))
        self.assertFalse(skeleton.has_joints(_frame(False)))

    def test_joint_angles_none_when_absent(self):
        self.assertIsNone(skeleton.joint_angles(_frame(False)))
        self.assertIsNone(skeleton.joint_vector(_frame(False)))

    def test_joint_angles_degrees(self):
        a = skeleton.joint_angles(_frame(), unit="deg")
        self.assertEqual(a[("index", "mcp")], 45.0)
        self.assertEqual(a[("thumb", "ip")], 40.0)

    def test_joint_angles_radians_default(self):
        a = skeleton.joint_angles(_frame())
        self.assertAlmostEqual(a[("index", "mcp")], math.radians(45.0))

    def test_joint_vector_order_and_length(self):
        v = skeleton.joint_vector(_frame(), unit="deg")
        self.assertEqual(len(v), 20)
        self.assertEqual(len(skeleton.JOINT_ORDER), 20)
        self.assertEqual(skeleton.JOINT_NAMES[0], "thumb_abd")
        idx = skeleton.JOINT_ORDER.index(("index", "pip"))
        self.assertEqual(v[idx], 60.0)

    def test_joint_vector_missing_fill(self):
        f = _frame()
        f.fingers["pinky"].joints_deg.pop("dip")       # drop one joint
        v = skeleton.joint_vector(f, unit="deg", missing=-999.0)
        self.assertEqual(v[skeleton.JOINT_ORDER.index(("pinky", "dip"))], -999.0)

    def test_bad_unit(self):
        with self.assertRaises(ValueError):
            skeleton.joint_angles(_frame(), unit="turns")

    def test_exports_on_package(self):
        for n in ("joint_angles", "joint_vector", "joint_positions", "has_joints", "JOINT_ORDER", "JOINT_NAMES"):
            self.assertTrue(hasattr(tarsio, n), n)


if __name__ == "__main__":
    unittest.main()
