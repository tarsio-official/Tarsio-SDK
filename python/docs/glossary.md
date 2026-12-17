# Glossary

Plain-language definitions of the terms used across the SDK and docs. New to hand tracking? Start here.

### Tracker module

The part of the device on the back of the hand. It tracks the fingertip sensors, computes every pose, and connects to
your computer over USB-C. The hand frame is fixed to it; `frame.hand` holds its data.

### Fingertip sensor

The small part on each nail, five in all, each cabled to the tracker module.
`frame["thumb"]` … `frame["pinky"]` are their poses and status.

### Pose

Where something is **and** how it's turned — a position plus an orientation. "Fingertip pose" = the fingertip's position
and the way it's rotated.

### Position

Where a point is, as three numbers `(x, y, z)` in **meters**, measured in a [coordinate frame](coordinate-frames.md). In
this SDK, positions are given in the hand frame unless you convert them.

### Orientation

Which way something is turned (not where it is). This SDK gives orientation as a [quaternion](#quaternion).

### Quaternion

A compact way to describe an orientation (a rotation), without the edge cases of angles, written as four numbers **`(w, x, y, z)`** with `w`
first. You don't need the math to use it: pass it to the [helpers](api.md#tarsio.transforms) to
get human-readable angles (`tarsio.transforms.to_euler` → roll, pitch, yaw), or to `finger.matrix` for a rotation
matrix. A unit quaternion has length 1, which these always are.

### Euler angles (roll, pitch, yaw)

An orientation written as three turns about three axes — the everyday "tilt and heading." Easier to read than a
quaternion, but with edge cases (gimbal lock), which is why this SDK uses quaternions. Convert with
`tarsio.transforms.to_euler` / `from_euler`.

### IMU (motion sensor)

**I**nertial **M**easurement **U**nit — a small motion sensor. Each fingertip has one; the
device blends it with its own measurement for a smoother pose (the `fused` flag). The `no_imu` flag means a fingertip's
IMU isn't answering.

### Frame (of data)

One snapshot of the whole hand at one instant: every finger's pose and status, plus the hand's orientation and some
timing fields. The device sends ~238 frames per second. (Not to be confused with a *coordinate frame*, below.)

### Coordinate frame

A set of axes that positions and orientations are measured against. This SDK uses three — the **hand frame** (fixed to
the tracker module on the back of the hand), the **fingertip frame** (fixed to each fingertip sensor), and the **world frame** (level
with the ground). Full detail in [Coordinate frames](coordinate-frames.md).

### Hand frame

The coordinate frame fixed to the tracker module on the back of the hand. Finger poses are given in it, so they describe the
fingers *relative to the hand* — they change when a finger bends, not when the whole hand moves.

### World frame

A coordinate frame that stays level with the ground (`+z` up), so you can place a fingertip "in the room."
`frame.hand.orientation` maps the hand frame into it; `frame.world_position("index")` does the conversion for you.

### Reference point and your own origin

The point on each fingertip sensor that `finger.position` gives, near the sensor's center. If the sensor sits in a
mount of yours, you can report a feature of the mount instead (a pad, a tool tip) by adding its offset in your program:
see [Defining your own origin](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#defining-your-own-origin).

### Re-zero

Telling the SDK "call the pose the hand is holding *now* the zero," so later readings are also reported relative to a
pose you chose (such as the hand lying flat). `hand.rezero()`; the results appear in the separate `*_zeroed` fields.
It's about the whole hand's pose: it never changes `position` or `quaternion`, and it doesn't move the point a
fingertip is reported at.

### Tracked

A per-finger flag: the finger has a real pose in this frame. **Always check it first** — read a finger's `position` and
`quaternion` only when `tracked` is `True`.

### Warm-up

The first ~150 ms after the device starts measuring, during which frames carry no poses yet. Those frames have
`valid=False`; skip them.

### fps / Hz / rate

How often data arrives. The device runs at **238 fps** (frames per second; "Hz" means the same). You can ask for fewer
with `rate_hz=` (the device sends less) or a `SubscriptionConfig(max_rate_hz=)` (one consumer gets less).

### Retargeting

Mapping a human hand's motion onto a robot hand or exoskeleton with different proportions. Developers typically do this
from the fingertip poses (or, for joint-space methods, the [joint angles](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#joint-angles-and-datasets)
from a Tarsio Studio export). The SDK provides the inputs; the retargeting is yours.
