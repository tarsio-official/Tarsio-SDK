"""What a frame of the device looks like in Python. All frames are immutable snapshots.

Frames and units
  * hand frame: the frame of the device on the back of the hand. Finger positions and
    orientations are in it, so they move with the fingers, not with the whole hand.
  * positions in meters, quaternions (w, x, y, z).
  * Finger.quaternion turns the fingertip frame (its sensor on the nail) into the hand frame.
  * HandOrientation.orientation turns the hand frame into a level world frame (z up; heading 0 is the hand's
    heading when the device started measuring). It is the whole hand's orientation in the room.
Every pose here is computed on the device; the SDK only reads it.
"""
from __future__ import annotations

import datetime
from dataclasses import asdict, dataclass, field
from typing import Optional

from ._math import matrix, qmul, qrotate

FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")
# Each finger's number: 1 thumb, 2 index, 3 middle, 4 ring, 5 pinky, the same on both hands.
FINGER_NUMBERS = {n: i + 1 for i, n in enumerate(FINGER_NAMES)}
# the order the device sends the fingers in, by hand
_WIRE_ORDER = {"right": ("index", "middle", "ring", "pinky", "thumb"),
               "left": ("pinky", "ring", "middle", "index", "thumb")}


def _wire_order(hand: Optional[str]) -> tuple:
    return _WIRE_ORDER.get(hand or "right", _WIRE_ORDER["right"])

Vec3 = tuple
Quat = tuple


@dataclass(frozen=True)
class Finger:
    """One fingertip in one frame. Use position and quaternion only when tracked is True.

    Attributes:
        name: "thumb", "index", "middle", "ring" or "pinky".
        number: the finger's number: 1 thumb, 2 index, 3 middle, 4 ring, 5 pinky (the same on both hands).
        position: the fingertip's position in the hand frame, meters (x, y, z).
        quaternion: the fingertip's orientation, fingertip frame -> hand frame, (w, x, y, z).
        tracked: the finger has a pose in this frame.
        fused: the pose combines the measurement with the fingertip's motion sensor.
        calibrated: the device has a calibration for this finger.
        signal: the finger's measurement is good.
        metal: metal near the finger; its position holds at the last clean frame until the metal is gone.
        held: the finger is still relative to the hand; its pose is held steady.
        no_imu: the fingertip's motion sensor isn't answering.
        position_zeroed: position minus its re-zero position (hand frame), after rezero(); else None.
        quaternion_zeroed: rotation since the re-zero, in the re-zero pose's frame, after rezero(); else None.
        track: the raw status bits behind the flags above (for support).
        joints_deg: joint angles in degrees; only on frames from a Tarsio Studio export, else None.
        joint_positions: joint positions (m, hand frame); only on frames from a Tarsio Studio export, else None.
    """
    name: str                          # "thumb", "index", "middle", "ring", "pinky"
    number: int                        # 1 thumb, 2 index, 3 middle, 4 ring, 5 pinky (FINGER_NUMBERS)
    position: Vec3                     # m, hand frame
    quaternion: Quat                   # finger -> hand frame, (w, x, y, z)
    tracked: bool                      # the finger has a pose this frame (README: Per-finger status)
    fused: bool                        # the pose combines the measurement with the fingertip's motion sensor
    calibrated: bool                   # the device has a calibration for this finger
    signal: bool                       # the finger's measurement is good
    metal: bool                        # metal near the finger: its position holds at the last clean frame
    held: bool                         # the finger is still relative to the hand; its pose is held steady
    no_imu: bool                       # the fingertip's motion sensor isn't answering
    position_zeroed: Optional[Vec3] = None     # position minus its re-zero position (hand frame), after rezero()
    quaternion_zeroed: Optional[Quat] = None   # rotation since the re-zero, in the re-zero pose's frame
    track: int = 0                     # the raw status bits behind the flags above (for support)
    joints_deg: Optional[dict] = None  # joint angles (deg), only in files exported from Tarsio Studio (export.JOINTS)
    joint_positions: Optional[dict] = None   # joint positions (m, hand frame), the same (export.POINTS)

    @property
    def matrix(self) -> tuple:
        """quaternion as a 3x3 rotation matrix (3 row tuples)."""
        return matrix(self.quaternion)


@dataclass(frozen=True)
class HandOrientation:
    """The whole hand's orientation in the room.

    Attributes:
        orientation: hand frame -> level world frame, (w, x, y, z); None until the device has it.
        still: the device reports the hand is holding still.
        orientation_zeroed: rotation since the re-zero, after rezero(); else None.
        sample_us: the device's microsecond clock at the orientation sample (wraps).
    """
    orientation: Optional[Quat]        # hand -> level world (None until the device has it); (w, x, y, z)
    still: bool = False                # the device reports the hand is holding still
    orientation_zeroed: Optional[Quat] = None  # rotation since the re-zero, after rezero()
    sample_us: int = 0                 # the device's microsecond clock at the orientation sample (wraps)


@dataclass(frozen=True)
class Frame:
    """One frame from the device: five fingertips and the hand's orientation. frame["index"] is a Finger; iterating
    gives the five Fingers.

    Attributes:
        counter: the device's frame counter (restarts when measuring starts).
        device_time_us: the device's microsecond clock at the frame (wraps every 71 min).
        host_time: time.monotonic() when the frame arrived.
        valid: a good frame (False during the ~150 ms warm-up after measuring starts).
        fingers: finger name -> Finger, thumb to pinky.
        hand: the whole hand's orientation (a HandOrientation).
        button_held: the device's button is held down now.
        button_presses: the button's press counter, 0-7 (wraps).
        dropped_before: frames lost on the link just before this one.
        time_s: frames read from a file only: seconds since the recording started; else None.
        unix_time: frames read from a file only: the frame's Unix time; else None.
    """
    counter: int                       # the device's frame counter (restarts with measuring)
    device_time_us: int                # the device's microsecond clock at the frame (wraps every 71 min)
    host_time: float                   # time.monotonic() when the frame arrived
    valid: bool                        # a good acquisition frame (False during the ~150 ms warm-up)
    fingers: dict                      # name -> Finger, in FINGER_NAMES order
    hand: HandOrientation              # the whole hand's orientation
    button_held: bool = False          # the device's button
    button_presses: int = 0            # its press counter, mod 8
    dropped_before: int = field(default=0)   # frames lost on the link just before this one
    # frames read from a file (tarsio.read) only: seconds since the recording started, and the frame's Unix
    # time; host_time is then time_s too
    time_s: Optional[float] = None
    unix_time: Optional[float] = None

    def __getitem__(self, name: str) -> Finger:
        return self.fingers[name]

    def __iter__(self):
        return iter(self.fingers.values())

    def to_dict(self) -> dict:
        """Plain dict / list form (for JSON, pandas, ...)."""
        d = asdict(self)
        d["fingers"] = {k: asdict(v) for k, v in self.fingers.items()}
        return d

    def world_position(self, name: str) -> Optional[Vec3]:
        """A fingertip's position in the level world frame (its hand-frame position turned by the hand's
        orientation), or None when the finger isn't tracked or the hand has no orientation yet. This is where the
        fingertip is in the room, up to the world frame's origin (the hand frame's), which the device doesn't place."""
        f = self.fingers[name]
        if not f.tracked or f.position is None or self.hand.orientation is None:
            return None
        return qrotate(self.hand.orientation, f.position)

    def world_quaternion(self, name: str) -> Optional[Quat]:
        """A fingertip's orientation in the world frame (fingertip frame -> world), or None as world_position."""
        f = self.fingers[name]
        if not f.tracked or self.hand.orientation is None:
            return None
        return qmul(self.hand.orientation, f.quaternion)

    def world_positions(self) -> dict:
        """{finger name -> world_position(name)} for all five (None where a finger has no world position)."""
        return {n: self.world_position(n) for n in self.fingers}


@dataclass(frozen=True)
class HandInfo:
    """Who the device is (Hand.info).

    Attributes:
        port: the serial port it is on.
        serial: the device's serial number ("3F9A-C210-7B4E"); tarsio.connect(serial=...) opens this device. None if
            the device doesn't report one.
        firmware: the firmware version, "major.minor.patch".
        hand: "right" or "left"; None if unknown.
        build: the firmware build ID (for support).
    """
    port: str
    serial: Optional[str]              # the device's serial number, e.g. "3F9A-C210-7B4E"
    firmware: str                      # "0.1.0"
    hand: Optional[str]                # "right" or "left", None if unknown
    build: str                         # the firmware build ID (for support)


@dataclass(frozen=True)
class Accuracy:
    """A fingertip's accuracy, measured when it was calibrated at the factory and kept on the device
    (Hand.accuracy()).

    Attributes:
        finger: "thumb", "index", "middle", "ring" or "pinky".
        position_um: position accuracy, micrometers rms; None if the calibration didn't measure it.
        repeatability_um: position repeatability, micrometers; None if the calibration didn't measure it.
        angle_deg: orientation accuracy, degrees rms; None if the calibration didn't measure it.
        angle_fused: angle_deg was measured on the fused pose (the measurement combined with the fingertip's motion
            sensor), the one frames carry when Finger.fused is True; else on the measurement alone.
        calibrated_unix: when the finger was calibrated (Unix time, seconds).
    """
    finger: str
    position_um: Optional[float]       # micrometers rms
    repeatability_um: Optional[float]  # micrometers
    angle_deg: Optional[float]         # degrees rms
    angle_fused: bool                  # angle_deg is the fused pose's
    calibrated_unix: int               # Unix time, s

    @property
    def calibrated_at(self) -> datetime.datetime:
        """When the finger was calibrated, as a UTC datetime."""
        return datetime.datetime.fromtimestamp(self.calibrated_unix, tz=datetime.timezone.utc)

    def to_dict(self) -> dict:
        """Plain dict form (for JSON)."""
        return asdict(self)


@dataclass(frozen=True)
class Zero:
    """A re-zero: each finger's pose and the hand orientation while the hand was held flat.

    Attributes:
        fingers: finger name -> (position, quaternion) of the fingers tracked during the hold.
        orientation: the hand's orientation during the hold (None if it had none).
        taken_at: when it was taken (time.time()).
        spread_mm: finger name -> how far it moved during the hold (mm).
        spread_deg: finger name -> how far it turned during the hold (degrees).
    """
    fingers: dict                      # name -> (position, quaternion) of the tracked fingers
    orientation: Optional[Quat]
    taken_at: float                    # time.time()
    spread_mm: dict = field(default_factory=dict)    # name -> how much it moved during the hold
    spread_deg: dict = field(default_factory=dict)


@dataclass(frozen=True)
class SubscriptionConfig:
    """How one consumer of frames() or on_frame() wants them delivered, without changing the device's rate.

      * capacity: how many frames to buffer for a frames() consumer before the oldest are dropped (a slow loop keeps
        the newest `capacity`). Ignored by on_frame() callbacks, which run inline as each frame arrives.
      * max_rate_hz: deliver at most this many frames a second to this consumer (the device keeps sending at full
        rate; the extras are skipped for this consumer only). None keeps every frame.

    SubscriptionConfig.latest() is newest-only (buffer of 1): a render loop that wants the freshest frame and doesn't
    mind missing the ones between. SubscriptionConfig.fifo() buffers in order for a loop that must see every frame."""
    capacity: int = 500
    max_rate_hz: Optional[float] = None

    @classmethod
    def latest(cls, max_rate_hz: Optional[float] = None) -> "SubscriptionConfig":
        """Keep only the newest frame (capacity 1): a consumer that wants the freshest, not every one."""
        return cls(capacity=1, max_rate_hz=max_rate_hz)

    @classmethod
    def fifo(cls, capacity: int = 500, max_rate_hz: Optional[float] = None) -> "SubscriptionConfig":
        """Buffer up to capacity frames in order (the default); the oldest are dropped if the consumer falls behind."""
        return cls(capacity=max(1, int(capacity)), max_rate_hz=max_rate_hz)
