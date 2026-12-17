"""Hand joint angles, in the form a robot wants them.

Joint angles are computed only in Tarsio Studio; the SDK never derives them. They
are present on frames that carry them -- frames read from a Tarsio Studio export (``tarsio.read("export.csv")``) or a
recording made from such frames. A live device frame carries fingertip poses, not joint angles, so on a live frame
these helpers return ``None``.

Pull the angles out as an ordered vector (``joint_vector``), in radians, and retarget them onto your own robot or
exoskeleton however you like. The hand has 20 joint angles: each finger has one abduction (sideways spread) joint and
three flexion joints. Thumb joints are ``(abd, cmc, mcp, ip)``; every other finger's are ``(abd, mcp, pip, dip)``.
"""
from __future__ import annotations

import math
from typing import Optional

from .export import FINGER_NAMES, JOINTS, POINTS

# The 20 joint angles in a fixed order: (finger, joint), finger by finger, base to tip.
JOINT_ORDER = tuple((f, j) for f in FINGER_NAMES for j in JOINTS[f])
# The same joints as flat names ("index_mcp", "thumb_ip", ...), aligned with JOINT_ORDER.
JOINT_NAMES = tuple(f"{f}_{j}" for f, j in JOINT_ORDER)

_DEG2RAD = math.pi / 180.0


def _scale(unit: str) -> float:
    if unit == "rad":
        return _DEG2RAD
    if unit == "deg":
        return 1.0
    raise ValueError(f"unit must be 'rad' or 'deg', not {unit!r}")


def has_joints(frame) -> bool:
    """True if this frame carries joint angles (a Tarsio Studio export, or a recording made from one)."""
    return any(f.joints_deg for f in frame.fingers.values())


def joint_angles(frame, *, unit: str = "rad") -> Optional[dict]:
    """``{(finger, joint): angle}`` for every joint the frame has, or ``None`` if it carries no joint angles.

    ``unit`` is ``"rad"`` (default, the robot convention) or ``"deg"``. A joint the frame left empty is omitted.
    """
    if not has_joints(frame):
        return None
    s = _scale(unit)
    out = {}
    for f in FINGER_NAMES:
        jd = frame.fingers[f].joints_deg or {}
        for j in JOINTS[f]:
            v = jd.get(j)
            if v is not None:
                out[(f, j)] = v * s
    return out


def joint_vector(frame, *, unit: str = "rad", missing: Optional[float] = None) -> Optional[tuple]:
    """The 20 joint angles as one ordered tuple (aligned with ``JOINT_ORDER`` / ``JOINT_NAMES``), or ``None`` if the
    frame carries no joint angles. A joint with no value becomes ``missing`` (default ``None``)."""
    a = joint_angles(frame, unit=unit)
    if a is None:
        return None
    return tuple(a.get(k, missing) for k in JOINT_ORDER)


def joint_positions(frame) -> Optional[dict]:
    """``{(finger, point): (x, y, z)}`` joint and fingertip positions (m, hand frame), or ``None`` if absent. For
    task-space (fingertip) retargeting. The points per finger: ``mcp``, ``pip``, ``dip``, ``tip``; the thumb's ``cmc``,
    ``mcp``, ``ip``, ``tip``."""
    if not any(f.joint_positions for f in frame.fingers.values()):
        return None
    out = {}
    for f in FINGER_NAMES:
        jp = frame.fingers[f].joint_positions or {}
        for pt in POINTS[f]:
            v = jp.get(pt)
            if v is not None:
                out[(f, pt)] = tuple(v)
    return out
