"""Turn the device's poses into the frame your program works in, with no numpy.

The device gives each fingertip in the hand frame (fixed to the back of the hand) and the hand's orientation in a
level world frame. These helpers do the small rotations you'd otherwise rewrite every time:

    import tarsio
    from tarsio import transforms as tf

    with tarsio.connect() as hand:
        f = hand.latest()
        tip = f.world_position("index")            # the fingertip in the room (hand frame orientation applied)
        roll, pitch, yaw = tf.to_euler(f.hand.orientation)   # the hand's tilt and heading, degrees

To place the hand in your own scene (a robot base, a camera, a VR headset), keep an explicit rigid Transform from
the hand/world frame to that frame and apply it; don't guess it:

    to_robot = tf.Transform(rotation=(...,), translation=(0.2, 0.0, 0.5))
    tip_robot = to_robot.apply(f.world_position("index"))

Quaternions are (w, x, y, z), unit length. Positions and translations are in meters. Angles are degrees unless
degrees=False.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Tuple

from ._math import qconj, qmul, qnorm, qrotate

Vec3 = Tuple[float, float, float]
Quat = Tuple[float, float, float, float]

IDENTITY: Quat = (1.0, 0.0, 0.0, 0.0)

# re-exported so a program need only import transforms
rotate = qrotate                    # rotate(q, v): the vector v turned by the quaternion q
compose = qmul                      # compose(a, b): b first, then a
conjugate = qconj
normalize = qnorm


def world_position(hand_orientation: Quat, finger_position: Vec3) -> Vec3:
    """A fingertip's hand-frame position turned into the level world frame by the hand's orientation. (Frame.world_position
    does this for you, returning None when the finger isn't tracked.)"""
    return qrotate(hand_orientation, finger_position)


def to_euler(q: Quat, degrees: bool = True) -> Vec3:
    """A quaternion as three readable angles, with R = Rz(yaw) Ry(pitch) Rx(roll): yaw about z, then pitch about the
    new y, then roll about the new x (the same as roll, pitch, yaw about the fixed x, y, z axes). Returns (roll,
    pitch, yaw). For the hand's orientation, roll and pitch are its tilt from level and yaw is its heading. degrees by default."""
    w, x, y, z = qnorm(q)
    # roll (x)
    roll = math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))
    # pitch (y), clamped at the poles
    sp = 2.0 * (w * y - z * x)
    pitch = math.asin(max(-1.0, min(1.0, sp)))
    # yaw (z)
    yaw = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
    out = (roll, pitch, yaw)
    return tuple(math.degrees(a) for a in out) if degrees else out


def from_euler(roll: float, pitch: float, yaw: float, degrees: bool = True) -> Quat:
    """The quaternion for (roll, pitch, yaw), R = Rz(yaw) Ry(pitch) Rx(roll): the inverse of to_euler."""
    if degrees:
        roll, pitch, yaw = (math.radians(a) for a in (roll, pitch, yaw))
    cr, sr = math.cos(roll / 2), math.sin(roll / 2)
    cp, sp = math.cos(pitch / 2), math.sin(pitch / 2)
    cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
    return qnorm((cr * cp * cy + sr * sp * sy, sr * cp * cy - cr * sp * sy,
                  cr * sp * cy + sr * cp * sy, cr * cp * sy - sr * sp * cy))


def to_axis_angle(q: Quat, degrees: bool = True) -> Tuple[Vec3, float]:
    """A quaternion as (axis, angle): a unit axis and how far the frame is turned about it. The angle is 0..180 deg;
    the axis is (1, 0, 0) when there is no rotation."""
    w, x, y, z = qnorm(q)
    angle = 2.0 * math.acos(max(-1.0, min(1.0, w)))
    s = math.sqrt(max(0.0, 1.0 - w * w))
    axis = (x / s, y / s, z / s) if s > 1e-9 else (1.0, 0.0, 0.0)
    return axis, (math.degrees(angle) if degrees else angle)


def from_axis_angle(axis: Vec3, angle: float, degrees: bool = True) -> Quat:
    """The quaternion for a rotation of angle about a (not necessarily unit) axis."""
    if degrees:
        angle = math.radians(angle)
    n = math.sqrt(sum(c * c for c in axis))
    if n == 0:
        return IDENTITY
    s = math.sin(angle / 2) / n
    return qnorm((math.cos(angle / 2), axis[0] * s, axis[1] * s, axis[2] * s))


def _vadd(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


@dataclass(frozen=True)
class Transform:
    """A rigid transform: a rotation then a translation, taking a point from one frame into another.

        p_target = rotation applied to p_source, then + translation

    Use it to carry the device's poses into your own frame (a robot base, a camera, a VR scene). Keep the transform
    you measured between the frames explicit; chain them with .then(). .inverse() goes back the other way."""
    rotation: Quat = IDENTITY          # the source frame's axes expressed in the target frame
    translation: Vec3 = field(default=(0.0, 0.0, 0.0))

    def apply(self, p: Vec3) -> Vec3:
        """A point in the source frame -> the same point in the target frame."""
        return _vadd(qrotate(self.rotation, p), self.translation)

    def rotate(self, v: Vec3) -> Vec3:
        """A direction (not a point) in the source frame -> the target frame (translation does not apply)."""
        return qrotate(self.rotation, v)

    def then(self, other: "Transform") -> "Transform":
        """self composed with other: a point goes through self first, then other (other.apply(self.apply(p)))."""
        return Transform(rotation=qnorm(qmul(other.rotation, self.rotation)),
                         translation=_vadd(qrotate(other.rotation, self.translation), other.translation))

    def inverse(self) -> "Transform":
        """The transform that undoes this one (target frame -> source frame)."""
        ri = qconj(self.rotation)
        t = qrotate(ri, self.translation)
        return Transform(rotation=ri, translation=(-t[0], -t[1], -t[2]))

    @classmethod
    def identity(cls) -> "Transform":
        return cls()

    @classmethod
    def from_axis_angle(cls, axis: Vec3, angle: float, translation: Vec3 = (0.0, 0.0, 0.0),
                        degrees: bool = True) -> "Transform":
        return cls(rotation=from_axis_angle(axis, angle, degrees), translation=translation)
