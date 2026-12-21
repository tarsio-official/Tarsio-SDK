# tarsio: the Tarsio Python SDK

[![License: MIT No Claude](https://img.shields.io/badge/license-MIT%20No%20Claude-blue)](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/LICENSE)

Read live hand tracking from a Tarsio device in a few lines of Python: where each fingertip is, how it is turned, how
the whole hand is turned in the room, and a status for every finger that tells you when to trust it. The SDK can also
*re-zero* the hand (use a pose you choose as the zero for later readings), record to a file, and put the device to
sleep.

- **Pure Python 3.9+**, one dependency (`pyserial`). Runs on Windows, macOS and Linux.
- **Nothing to set up.** Every pose is computed on the tracker module at 238 frames per second; the SDK just reads the
  results over USB-C — no model, calibration or training on your side.

**The parts.** A Tarsio device has two kinds of parts, and this README calls them by these names:

- The **tracker module**, on the back of the hand. It tracks the fingertip sensors, computes every pose, and connects
  to your computer over USB-C. The [hand frame](#coordinate-frames) is fixed to it, and `frame.hand` holds its data.
- Five **fingertip sensors**, one on each nail, each cabled to the tracker module.
  `frame["thumb"]` … `frame["pinky"]` are their poses and status.

![A Tarsio device on the back of a right hand: the tracker module, the five fingertip sensors cabled to it, and the USB-C cable](docs/parts.png)

**New here?** Go to [Install](#install), then [Quick start](#quick-start) — you'll see tracking in under a minute —
then set up your [coordinates](#coordinate-frames).
Deeper reference (coordinate frames, file format, the full API) is in [Documentation](#documentation). New to the terms
(quaternion, IMU, hand frame, re-zero)? See the [glossary](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/docs/glossary.md).

> **What this SDK is — and isn't.**
> - **It is** the way to read a Tarsio device from Python: live fingertip poses and hand orientation, per-finger status,
>   re-zeroing, recording to files, and two hands at once.
> - **It does not run the hand model.** The device computes the fingertip poses; the *hand model* (and the
>   **joint angles** derived from it) lives only in Tarsio Studio. The SDK reads joint angles when they're present in a
>   Tarsio Studio export — it never derives them. See [Joint angles and datasets](#joint-angles-and-datasets).
> - **No internet, account or cloud.** Everything runs locally over USB.

## Contents

**Getting started**
- [Supported devices](#supported-devices) · [Requirements](#requirements) · [Install](#install) · [Quick start](#quick-start) · [Connecting](#connecting)

**Coordinates (set these up before you read data)**
- [Coordinate frames](#coordinate-frames) · [Coordinate helpers](#coordinate-helpers) · [Defining your own origin](#defining-your-own-origin)

**Reading the hand**
- [Reading frames](#reading-frames) · [What a frame holds](#what-a-frame-holds) · [Per-finger status](#per-finger-status) · [Measured accuracy](#measured-accuracy) · [Re-zero](#re-zero) · [Sleep (idle)](#sleep-idle) · [Two hands](#two-hands)

**Recording and data**
- [Recording to a file](#recording-to-a-file) · [Joint angles and datasets](#joint-angles-and-datasets)

**Reference**
- [Errors](#errors) · [Platform notes and troubleshooting](#platform-notes-and-troubleshooting) · [Support](#support) · [Examples](#examples) · [Documentation](#documentation) · [Development](#development)

## Supported devices

| Device | What it tracks |
|---|---|
| **Tarsio TS1** | A tracker module for the back of the hand and five fingertip sensors: all five fingertips, tracked relative to the back of the hand, at 238 frames per second, over USB-C. It fits on wearables, exoskeletons and other hand-worn hardware. |

Future Tarsio devices are designed to use the same frames, fields and calls, so code written for this SDK is meant to
keep working with them.

## Requirements

- A supported **Tarsio device**, fitted on the hand: the tracker module on the back of the hand and a fingertip sensor
  on each nail.
- A **data-capable USB-C cable** (not a charge-only one). The device is bus-powered — no battery, no other supply. Each
  device needs its own USB port (on the computer or a powered hub); an underpowered port reports
  `HandError: ... check the USB-C power` when streaming starts.
- **Python 3.9+** with `venv`. `pyserial` 3.5+ installs automatically with the SDK.
- The device appears as a **serial (COM) port**. Its driver is built into macOS and Linux; on Windows it arrives
  through Windows Update the first time you plug the device in.
- **Linux only:** permission to use serial ports — be in the `dialout` group (the [Install](#install) block sets this
  up).
- **Close Tarsio Studio** (or anything else using the device) first: only one program can hold the USB port at a time.

## Install

Install the SDK into its own virtual environment. (Ubuntu, Debian and Homebrew Python refuse `pip install` outside one,
with "externally-managed-environment".) Paste a block as-is.

**Ubuntu / macOS:**

```bash
# Ubuntu only, once: enable venv and serial-port access, then log out and back in
# sudo apt install python3-venv && sudo usermod -aG dialout $USER
python3 -m venv ~/tarsio-env
~/tarsio-env/bin/pip install tarsio-sdk
~/tarsio-env/bin/tarsio info
```

**Windows (PowerShell):**

```powershell
py -m venv $HOME\tarsio-env
& $HOME\tarsio-env\Scripts\pip install tarsio-sdk
& $HOME\tarsio-env\Scripts\tarsio info
```

> **The package is `tarsio-sdk`; your code imports it as `tarsio`.** Don't `pip install tarsio`: that name belongs to
> an unrelated project.

- **It worked** when pip ends with `Successfully installed ... tarsio-sdk-0.2.0` and `tarsio info` lists your device.
- **Upgrade** with `pip install -U tarsio-sdk` (the same environment's `pip`). Running the block again is safe.
- **From source** (the newest code, or to run the [examples](#examples)): `git clone
  https://github.com/tarsio-official/Tarsio-SDK.git`, then `pip install ./Tarsio-SDK/python` in place of
  `pip install tarsio-sdk`.

**Run your scripts with the environment's Python:** `~/tarsio-env/bin/python script.py` (Windows:
`$HOME\tarsio-env\Scripts\python script.py`). Plain `python` is a different interpreter and will fail with
`ModuleNotFoundError: No module named 'tarsio'` — see [Troubleshooting](#platform-notes-and-troubleshooting). You can
instead `source ~/tarsio-env/bin/activate` (Windows: `& $HOME\tarsio-env\Scripts\Activate.ps1`) and then just type
`python` and `tarsio`. Already in your own project's virtual environment? Install into that one.

## Quick start

Fit the device on the hand and plug it in. **Fastest check, no code** — these two commands confirm it's alive and
streaming:

```bash
~/tarsio-env/bin/tarsio info        # lists each device: hand, firmware, serial number
~/tarsio-env/bin/tarsio stream      # prints the five fingertip positions (mm) for 5 s
```

You should see something like this (the exact numbers will differ):

```text
$ tarsio info
HandInfo(port='/dev/ttyUSB0', serial='3F9A-C210-7B4E', firmware='0.1.0', hand='right', build='a1b2c3d')
{'uptime_ms': 5213, 'state': 'stopped'}

$ tarsio stream
#   1904  thumb   48.2  -61.0  -29.7 | index    9.8 -101.3  -31.2 | middle   -2.1  -99.0  -28.4 | ring  -19.8  -82.6  -24.1 | pinky  -36.4  -58.9  -19.7
#   1912  thumb   48.3  -60.9  -29.7 | index    9.9 -101.2  -31.1 | middle   -2.0  -99.1  -28.4 | ring  -19.7  -82.7  -24.1 | pinky  -36.3  -59.0  -19.7
...
```

(An untracked finger shows `--` instead of numbers.)

> **No device found?** Close Tarsio Studio (and anything else using it); on Linux make sure you're in the `dialout`
> group (above); check the cable carries data (not charge-only). A device that's listed but errors on `stream` is
> usually on an underpowered USB port — try another port or a powered hub.

Now the same in Python. Save this as `my_first_tarsio.py`:

```python
import tarsio

with tarsio.connect() as hand:                 # finds the device on USB and starts streaming
    print(hand.info)                           # serial, firmware, hand ("right" / "left")
    for frame in hand.frames(seconds=5):       # every frame, as it arrives
        index = frame["index"]
        if index.tracked:                      # only read a pose when the finger is tracked
            print("index fingertip (mm):", [round(1000 * c, 1) for c in index.position])
```

Run it: `~/tarsio-env/bin/python my_first_tarsio.py` (Windows: `& $HOME\tarsio-env\Scripts\python my_first_tarsio.py`).
You should see:

```text
HandInfo(port='/dev/ttyUSB0', serial='3F9A-C210-7B4E', firmware='0.1.0', hand='right', build='a1b2c3d')
index fingertip (mm): [9.8, -101.3, -31.2]
index fingertip (mm): [9.9, -101.2, -31.1]
...
```

From here, set up your [coordinates](#coordinate-frames) (and [your own origin](#defining-your-own-origin) if the
sensors sit in a mount of yours), then add [re-zeroing](#re-zero), [recording](#recording-to-a-file), or a
[second hand](#two-hands).

> **Reading the snippets below.** A block that begins with `import tarsio` runs on its own. Shorter blocks continue from
> a connected `hand` (inside a `with tarsio.connect() as hand:`) or from a `frame` you already have, and names like
> `use(...)`, `warn(...)` or `render(...)` are placeholders for your own code.

### The `tarsio` command

| Command | What it does |
|---|---|
| `tarsio info` | Lists every device plugged in: its hand, firmware and serial number, and each fingertip's [measured accuracy](#measured-accuracy) |
| `tarsio stream` | Prints the five fingertip positions (mm) for 5 s (`--seconds`; `--rate`, default 30 lines a second) |
| `tarsio stream --json` | One JSON object per frame, for piping into other tools |
| `tarsio record -o session.csv` | Saves frames to a file until Ctrl+C (`--seconds` for a set time): see [Recording](#recording-to-a-file) |
| `tarsio record -o session.csv --hand both` | Both hands at once, a file each (`session_left.csv`, `session_right.csv`) |
| `tarsio convert session.csv -o session.jsonl` | Writes a saved file again in another format |
| `tarsio rezero -o zero.json` | Re-zeroes on the pose the hand holds now and saves it; `hand.load_zero("zero.json")` uses it in your program (see [Re-zero](#re-zero)) |
| `tarsio idle` / `tarsio wake` | Puts the devices to sleep / wakes them |

With two devices plugged in, `stream`, `record` and `rezero` use the right hand; add `--hand left` for the other, or
`--port` to name a serial port. `info`, `idle` and `wake` act on every device unless you name one.

## Connecting

`tarsio.connect()` finds a Tarsio device on USB by itself and returns a `tarsio.Hand` — your connection to that device,
used for everything below. Use it as a context manager (or call `hand.close()`) so the port is released:

```python
with tarsio.connect() as hand:
    ...

# With more than one device plugged in, say which:
right = tarsio.connect(hand="right")
left  = tarsio.connect(hand="left")
# or by serial number / port:  tarsio.connect(serial="3F9A-C210-7B4E"),  tarsio.connect("COM7"),  tarsio.connect("/dev/ttyUSB0")
```

`tarsio.find_ports()` lists the ports that look like a Tarsio device. The device's identity is in `hand.info`: `serial`
(its serial number), `firmware`, `build` (the firmware build, for support), `hand` (`"right"`, `"left"`, or `None` if unknown), and `port`. Two hands at once:
see [Two hands](#two-hands).

## Coordinate frames

Set these up before you use the readings: which frame your program works in, and which point on each fingertip you want.
This section covers the device's own frames, [Coordinate helpers](#coordinate-helpers) takes poses into a frame of
your own (the room, a robot base, a camera), and [Defining your own origin](#defining-your-own-origin) moves a
fingertip's point to a feature on your own mount.

The device measures each fingertip relative to the **back of the hand**: a fingertip sensor on each nail, the tracker
module on the back of the hand. Three right-handed frames (x × y = z, on both hands) follow:

![The hand frame and a fingertip frame, seen from the back of a right hand and from the thumb side](docs/axes.png)

- **Hand frame** — fixed to the tracker module on the back of the hand. Finger positions and orientations are given in it, so
  they describe the fingers relative to the hand (they change when a finger bends, not when the whole hand moves). `+x`
  across to the thumb (right hand), `+y` toward the wrist, `+z` out of the back of the hand.
- **Fingertip frame** — fixed to each fingertip sensor. `finger.quaternion` turns it into the hand frame.
- **World frame** — level with the ground (`+z` up). `frame.hand.orientation` turns the hand frame into it, so you can
  place a fingertip in the room: `frame.world_position("index")` does this for you (`None` when the finger isn't
  tracked or the hand has no orientation yet), and `frame.world_positions()` / `frame.world_quaternion("index")` give
  all five / the orientation.

**Units and conventions:** positions in **meters**; rotations as unit **quaternions `(w, x, y, z)`**, `w` first;
`finger.quaternion` maps the fingertip frame to the hand frame (`v_hand = R(q) · v_fingertip`), `hand.orientation` maps
the hand frame to the world frame.

→ Full detail — exact axis directions, example readings, the fingertip/thumb orientation, and the Tarsio Studio
yaw/pitch/roll conversion — is in [**docs/coordinate-frames.md**](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/docs/coordinate-frames.md).

## Coordinate helpers

`tarsio.transforms` turns the device's poses into the frame your program works in, with no numpy:

```python
from tarsio import transforms as tf

# `frame` is one you got from hand.frames() or hand.latest()
tip = frame.world_position("index")                       # the fingertip in the world frame (the room)
roll, pitch, yaw = tf.to_euler(frame.hand.orientation)    # the hand's tilt and heading, degrees
axis, angle = tf.to_axis_angle(frame["index"].quaternion)

to_robot = tf.Transform(rotation=tf.from_euler(0, 0, 90), translation=(0.2, 0.0, 0.5))   # the one you measured
tip_in_robot_base = to_robot.apply(tip)
```

`Transform` is a rigid rotation-then-translation into your own frame (a robot base, a camera, a VR scene). Keep the
transform you measured between frames explicit; chain them with `.then()` and undo one with `.inverse()`. Also:
`tf.from_euler`, `tf.from_axis_angle`, `tf.rotate(q, v)`.

## Defining your own origin

`finger.position` is a reference point near the center of the fingertip sensor, and `finger.quaternion` gives the
sensor's own axes (the [fingertip frame](#coordinate-frames): `+x` toward the knuckle, `+y` across the nail, `+z` out of
the nail). If your hardware holds the sensor in a mount of its own (a glove insert, a fingertip cap, a stylus), you
usually want the pose of a feature on that mount instead: a contact pad, a datum pin, a tool tip. You describe that
feature once, as an **offset** from the reference point along the sensor's axes, and your program applies it to every
frame. Nothing changes on the device.

The steps: [build the mount](#what-to-build-your-mount-from) from the right materials, find the offset
([from your CAD](#finding-the-offset-from-your-cad) or [by measuring it](#measuring-the-offset-on-the-hand)),
[use it in your program](#using-the-offset-in-your-program), [check it](#checking-the-offset), and
[save it](#keeping-the-offset-between-sessions).

### What the offset is

![The offset from the sensor's reference point to a pad on a mount, seen from the thumb side and from above](docs/origin_offset.png)

The offset is where the feature is, measured from the reference point along the sensor's own axes, in meters. Those
axes turn with the fingertip, so the offset is the same in every pose: you measure it once. In the drawing the pad sits
6 mm toward the fingertip (`-x`), 19 mm below the sensor, into the finger (`-z`), and on the sensor's centerline
(`y` = 0), so the offset is `(-0.006, 0.0, -0.019)`.

If the feature needs axes of its own (a tool that points somewhere, a pad whose normal you care about), also give its
rotation: how its axes are turned from the sensor's. Most mounts don't need one: use `tf.IDENTITY`, and the feature
keeps the sensor's axes. A left-hand mount that mirrors a right-hand one has the opposite sign of `y`, so describe each
hand's mounts separately.

### What to build your mount from

Metal close to the fingertip sensor changes what it reads. The effect grows quickly as the metal gets closer, so what
matters most is the material within a couple of centimeters of the sensor.

- **No metal fasteners to secure the fingertip sensor or the tracker module:** no metal screws, nuts,
  threaded inserts, pins or clips. Use plastic screws (nylon, PEEK), a snap fit, a strap or adhesive.
- **Plastics are fine anywhere:** 3D-printed PLA, PETG, nylon or resin; machined acetal (Delrin) or PEEK; cast
  urethane; rubber, foam, fabric, wood.
- **No steel or iron near the sensor** (springs, bearings, a frame). Steel is the worst material for the sensor: a small
  steel part a few millimeters away can move the reading by several millimeters. "Stainless" doesn't make it safe: the
  400-series stainless steels are magnetic, and so is 304 once it's been machined or bent.
- **No metal loop around the sensor:** a band, clamp ring, tube or shell of any metal (aluminum and copper too) that
  goes all the way around the sensor disturbs it, even when the metal isn't magnetic. Make it plastic, or leave a gap
  in it. The same goes for metal plating, conductive paint or metallized film on the parts around the sensor.
- **No magnets** near the sensor (magnetic quick-releases, magnetic retention).
- **The tracker module counts too:** metal near the tracker module affects every finger, so the same rules apply
  around it.

**Fixing metal to the sensor doesn't make it safe.** A metal screw that moves with the sensor can seem like part of the
sensor, but it isn't:
- The screw changes the sensor's reading by an amount that depends on how the finger is turned, so the pose comes out
  wrong and no offset can take it out.
- The effect isn't constant either: with a steel screw it changes with temperature, with how tight the screw is, and
  after it has been near a magnet.
- The device may not warn you: `metal` can stay off while the pose is wrong.

**Test a part before you design it in.** Lay the hand on the table, still, with the finger tracked. Run this once with
nothing in your other hand, to see how much the reading moves on its own; then again, bringing the part (a piece of the
material, or any metal part that will sit nearby) to where it will sit, without touching the sensor:

```python
import math
import tarsio

def mean_mm(hand, name, seconds=2):
    pts = [f[name].position for f in hand.frames(seconds=seconds) if f.valid and f[name].tracked]
    return [1000 * sum(c) / len(pts) for c in zip(*pts)]

with tarsio.connect() as hand:
    before = mean_mm(hand, "index")
    input("Hold the part where it will sit (don't touch the sensor), then press Enter ")
    after = mean_mm(hand, "index")
    print(f"moved {math.dist(before, after):.2f} mm")
```

If the part moves the reading by more than about 0.2 mm beyond what it moves on its own, or turns `finger.metal` on,
keep it farther from the sensor or pick another material.

### Finding the offset from your CAD

![Finding the offset in a CAD assembly: a coordinate system at the sensor's origin, one at the feature, and the measurement between them](docs/origin_cad.png)

1. **Put the sensor in your assembly.** Mate the fingertip sensor's 3D model in your mount, sitting the way your parts
   really hold it. The model's origin is the reference point and its axes are the fingertip frame's (ask
   [support](#support) for the model).
2. **Mark the sensor's frame.** Add a coordinate system at the model's origin, on its axes (`CS_Sensor` in the drawing).
3. **Mark your feature.** Add a coordinate system at the feature (`CS_Pad`). If the feature needs axes of its own, line
   this one up with them.
4. **Measure.** Measure `CS_Pad`'s origin from `CS_Sensor`, along `CS_Sensor`'s axes. (Most CAD tools' measure command
   can give coordinates relative to a coordinate system you pick.) In the drawing: X -6.00, Y 0.00, Z -19.00 mm.
5. **Write it in meters:** `(-0.006, 0.0, -0.019)`. With no rotation between the two coordinate systems, the rotation
   is `tf.IDENTITY`. If there is one, read it as turns about `CS_Sensor`'s fixed x, then y, then z axes (roll, pitch,
   yaw: `R = Rz(yaw)·Ry(pitch)·Rx(roll)`) and use `tf.from_euler(roll, pitch, yaw)`; a single turn about one axis is
   `tf.from_axis_angle(axis, degrees)`.

A CAD offset is as good as the model and your parts: print tolerances and how the sensor seats in the mount add up.
For better than about a millimeter, or to check a CAD number, measure the offset on the hand (next): that measures
your actual sensor in your actual mount.

### Measuring the offset on the hand

![Measuring the offset: the feature rests in a dimple while the fingertip rocks around it](docs/origin_pivot.png)

No CAD needed: rest the feature on one fixed point and rock the fingertip around it. The feature is the one point of
the mount that doesn't move, so the readings pin it down: the reference point moves on a sphere around the feature,
and the sphere's radius is the offset's length.

1. **Make a dimple** the feature can sit in without sliding: a countersink drilled in a plastic or wood block (not
   metal), taped to the table next to the hand.
2. **Keep the hand still.** Lay the hand on the table so the tracker module can't move relative to the block. Only the finger
   moves.
3. **Record.** Put the feature in the dimple, start the script below, and for 8 seconds tilt the fingertip about ±30°
   side to side and forward and back, keeping the feature in the dimple: no sliding, no lifting. (Tilting one way only
   leaves part of the offset unknown.)
4. **Read the fit.** The script prints the offset and an rms error. Under 1 mm is a good fit; more means the feature
   slid or the hand moved, so record again.
5. **Repeat** two or three times. The offsets should agree within about 0.5 mm; use their average.

```python
import numpy as np        # pip install numpy (only for this fit; the SDK itself doesn't need it)
import tarsio
from tarsio import transforms as tf

def pivot_offset(samples):
    """samples: (position, quaternion) pairs taken while the feature rests on one fixed point. Returns the feature's
    offset in the fingertip frame and the fixed point in the hand frame (both in m), and the fit's rms error (m)."""
    rows, rhs = [], []
    for p, q in samples:
        R = np.array([tf.rotate(q, axis) for axis in np.eye(3)]).T     # fingertip frame -> hand frame
        rows.append(np.hstack([R, -np.eye(3)]))                         # position + R . offset = fixed point
        rhs.append(-np.asarray(p))
    A, b = np.vstack(rows), np.concatenate(rhs)
    x = np.linalg.lstsq(A, b, rcond=None)[0]
    rms = float(np.sqrt(np.mean((A @ x - b) ** 2)))
    return tuple(x[:3]), tuple(x[3:]), rms

with tarsio.connect() as hand:
    input("Feature in the dimple, hand still. Press Enter, then rock the fingertip for 8 s ")
    samples = [(f["index"].position, f["index"].quaternion)
               for f in hand.frames(seconds=8) if f.valid and f["index"].tracked]

offset, point, rms = pivot_offset(samples)
print(f"offset ({offset[0] * 1000:.1f}, {offset[1] * 1000:.1f}, {offset[2] * 1000:.1f}) mm,  rms {rms * 1000:.1f} mm")
```

### Using the offset in your program

```python
import tarsio
from tarsio import transforms as tf

# Each mount's feature in the fingertip frame: (offset in m, rotation). Here the index finger's pad from the drawings:
# 6 mm toward the fingertip, 19 mm below the sensor, with the sensor's own axes.
MOUNTS = {"index": ((-0.006, 0.0, -0.019), tf.IDENTITY)}

def mount_pose(finger, offset, rotation=tf.IDENTITY):
    """The feature's position (hand frame, m) and orientation (feature frame -> hand frame)."""
    turned = tf.rotate(finger.quaternion, offset)          # the offset turns with the fingertip
    position = tuple(p + d for p, d in zip(finger.position, turned))
    return position, tf.compose(finger.quaternion, rotation)

with tarsio.connect() as hand:
    for frame in hand.frames(seconds=5):
        index = frame["index"]
        if index.tracked:
            pad, pad_q = mount_pose(index, *MOUNTS["index"])
            print(f"pad at {pad[0] * 1000:6.1f} {pad[1] * 1000:6.1f} {pad[2] * 1000:6.1f} mm")
```

The offset is turned by the fingertip's quaternion before it's added because the feature moves with the sensor: a fixed
offset added straight to `position` is right in one pose only. The result is in the hand frame like any finger pose,
so the [coordinate helpers](#coordinate-helpers) take it into the room or your robot's frame (`tf.world_position`, a
`Transform`). As with `position`, use it only while the finger is `tracked`.

### Checking the offset

Put the feature back in the dimple and rock the fingertip again, this time watching where your program puts the
feature. It should stay put (this block continues from the one above):

```python
import numpy as np

with tarsio.connect() as hand:
    pads = np.array([mount_pose(f["index"], *MOUNTS["index"])[0]
                     for f in hand.frames(seconds=8) if f.valid and f["index"].tracked])
print(f"spread {1000 * np.linalg.norm(pads - pads.mean(axis=0), axis=1).max():.1f} mm")
```

With the right offset the spread stays within a couple of millimeters. A wrong sign, a swapped axis, or millimeters
where meters belong shows up as a spread of many millimeters.

### Keeping the offset between sessions

The offsets live in your program, not on the device: it always reports the fingertip sensor's own reference point, so
a power cycle changes nothing on its side, and your program applies the offsets again each time it starts. Save them
once and load them at startup, one file per device if your mounts differ:

```python
import json
from pathlib import Path

path = Path(f"mounts_{hand.info.serial}.json")
path.write_text(json.dumps({name: [list(o), list(r)] for name, (o, r) in MOUNTS.items()}))     # once, after measuring
MOUNTS = {name: (tuple(o), tuple(r)) for name, (o, r) in json.loads(path.read_text()).items()}  # at each start
```

If you take a sensor out of its mount and put it back, measure again unless the mount holds it the same way every
time. Tarsio Studio doesn't know your mounts: its live pose, Copy and exports stay at the sensor's reference point, as
do recordings made with the SDK. Apply `mount_pose` when you read them back.

## Reading frames

There are three ways to read frames — pick the one that fits your program:

- **`for frame in hand.frames(seconds=None, count=None)`** gives every frame in order. It blocks while it waits and
  stops after `seconds` or `count`, or when you `break`. If your loop falls more than ~2 seconds behind, the oldest
  frames are dropped; if no frame arrives for 2 seconds, it raises `HandError`.
- **`hand.latest()`** returns the newest frame — for a render loop that runs at its own pace.
- **`hand.on_frame(callback)`** calls `callback(frame)` for every frame on the SDK's reader thread (keep it quick). It
  returns a function that removes the callback.

`tarsio.connect(..., rate_hz=60)` limits how many frames per second the *device* sends (the default is every frame).

### Choosing how frames are delivered (advanced)

`frames()` and `on_frame()` take a `config=` (`tarsio.SubscriptionConfig`) that controls delivery to *that one
consumer*, without changing the device's rate:

- `SubscriptionConfig.latest(max_rate_hz=None)` — keep only the newest frame (buffer of 1): a render loop that wants
  the freshest pose and doesn't mind missing the ones between.
- `SubscriptionConfig.fifo(capacity=500, max_rate_hz=None)` — buffer in order (the default); the oldest are dropped if
  the consumer falls behind.
- `max_rate_hz` caps how many frames a second this consumer gets (others still get the full rate).

```python
for frame in hand.frames(config=tarsio.SubscriptionConfig.latest()):      # always the freshest
    render(frame)
hand.on_frame(log_it, config=tarsio.SubscriptionConfig(max_rate_hz=10))   # this callback at most 10 a second
```

## What a frame holds

Each frame is an immutable snapshot. `frame["thumb"]`, `frame["index"]`, `frame["middle"]`, `frame["ring"]` and
`frame["pinky"]` are its fingers, and `for finger in frame:` goes through all five, thumb first.

| | Field | Meaning |
|---|---|---|
| each finger | `name` | `"thumb"`, `"index"`, `"middle"`, `"ring"` or `"pinky"` |
| | `position` | fingertip position, m, in the [hand frame](#coordinate-frames) |
| | `quaternion`, `matrix` | fingertip orientation (fingertip frame → hand frame); a unit quaternion `(w, x, y, z)`, `w` first |
| | `position_zeroed`, `quaternion_zeroed` | the same, relative to the last [re-zero](#re-zero) (`None` before one, or while not tracked) |
| | `tracked`, `calibrated`, `signal`, `fused`, `metal`, `held`, `no_imu` | the finger's status: see [Per-finger status](#per-finger-status) |
| | `number` | the finger's number, the same on both hands: 1 thumb, 2 index, 3 middle, 4 ring, 5 pinky |
| | `track` | the raw status bits behind the flags above (for support) |
| `frame.hand` | `orientation` | hand frame → world frame; `None` until the device has it |
| | `orientation_zeroed` | relative to the last re-zero (`None` before one) |
| | `still` | the device reads the whole hand as holding still |
| | `sample_us` | the device's microsecond clock when that orientation was measured |
| the frame | `valid` | `False` during the ~150 ms **warm-up** after the device starts measuring: skip those frames |
| | `counter` | the device's frame number (restarts when measuring restarts) |
| | `device_time_us` | the device's microsecond clock at the frame (wraps every ~71 minutes) |
| | `host_time` | your computer's `time.monotonic()` when the frame arrived |
| | `dropped_before` | frames lost on the USB link just before this one (normally 0) |
| | `button_held`, `button_presses` | the tracker module's button: held down now, and a press counter that counts 0–7 and wraps |

`frame.to_dict()` gives the frame as plain dicts and lists, for JSON or pandas. The zeroed fields:
`position_zeroed` is the fingertip's position minus its re-zero position (hand frame); `quaternion_zeroed` is the
rotation since the re-zero, in the fingertip's frame as it was at the re-zero.

## Per-finger status

Every finger in every frame carries status flags: whether the pose is there to use, and how the device got it. Most of
the time a finger reads `tracked`, `calibrated`, `signal` and `fused`, with the others off.

| Flag | When it's `True` | What to do |
|---|---|---|
| `tracked` | The finger has a pose in this frame. | **Check this first.** Use `position` and `quaternion` only when it's `True`; otherwise they're an old or empty value, not this frame's pose. |
| `calibrated` | The fingertip sensor has its factory calibration, stored on the device. | Always `True` on a working device. If `False`, that finger is never tracked: contact [support](#support). |
| `signal` | The fingertip sensor is receiving a strong signal. | While `False` the finger may still be tracked, but noisier. If `False` *and* never tracked, the fingertip sensor is probably unplugged from the tracker module or its cable is damaged. |
| `fused` | The pose blends the device's measurement with the fingertip's motion sensor (smoother, keeps up with fast moves). | When `False` but tracked, the pose comes from the measurement alone — normal for a moment after startup. If it stays `False`, look at `no_imu`. |
| `no_imu` | The fingertip's motion sensor (IMU) isn't answering, so the pose comes from the measurement alone. | The finger is still tracked. If it stays on, check that the finger's cable is plugged in firmly. |
| `metal` | Metal near the fingertip disturbs the measurement, so the device stops trusting it for that finger. | Stays tracked; position holds at the last clean frame and orientation follows the motion sensor. Move away from metal (watch, ring, metal table edge, laptop); it clears itself. |
| `held` | The finger isn't moving relative to the hand, so the device holds its pose steady. | Nothing to do: the pose is good. Informational. |

A typical loop:

```python
for frame in hand.frames():
    if not frame.valid:
        continue                                  # warm-up: no poses yet
    for finger in frame:
        if not finger.tracked:
            continue                              # no pose this frame: keep your last value, or grey the finger out
        use(finger.position, finger.quaternion)
        if finger.metal:
            warn(f"{finger.name}: metal nearby, position frozen")
```

The whole hand has two flags of its own: `frame.hand.orientation is None` means the device doesn't have the hand's
orientation yet (just after startup); `frame.hand.still` is `True` while the hand is held still.

## Measured accuracy

Each fingertip's accuracy is measured when the device is calibrated at the factory, and the device keeps the figures.
`hand.accuracy()` reads them: a dict from finger name to an `Accuracy`, thumb to pinky.

```python
for name, acc in hand.accuracy().items():
    if acc is None:
        print(name, "no figures on the device")
        continue
    print(f"{name}: ±{acc.position_um:.0f} µm, ±{acc.angle_deg:.2f}°, calibrated {acc.calibrated_at:%Y-%m-%d}")
```

| Field | Unit | Meaning |
|---|---|---|
| `position_um` | µm rms | Position accuracy, measured at the calibration |
| `repeatability_um` | µm | Position repeatability, measured at the calibration |
| `angle_deg` | ° rms | Orientation accuracy, measured at the calibration |
| `angle_fused` | | `True` when `angle_deg` was measured on the fused pose, the one frames carry when `fused` is `True` |
| `calibrated_unix`, `calibrated_at` | | When the finger was calibrated: Unix time, and the same as a UTC `datetime` |

A figure the calibration didn't measure is `None`. A finger is `None` when the device holds no figures for it: it was
calibrated before the device kept them, or isn't calibrated. With a firmware older than the figures, every finger is
`None`. The figures are read once per connection; streaming carries on while they are read. `HandPair.accuracy()` gives
both hands' as `{side: ...}`.

Every recording's description (`session.csv.meta.json`) carries the figures too, under `device` → `accuracy`, so a
dataset keeps the accuracy of the device that recorded it.

## Re-zero

Re-zero is about the hand as a whole, not the fingertip sensors. `hand.rezero()` records the pose the hand holds now
(such as lying flat) as a reference, and from then on every frame also carries readings relative to that pose. **It
doesn't touch the poses themselves:** `position` and `quaternion` stay exactly what the device reports, from the same
reference point and in the same frames. Re-zero only adds the separate `_zeroed` fields next to them. To move the point
a fingertip is reported at, or turn its axes, see [Defining your own origin](#defining-your-own-origin); to work in a
frame of your own (a robot, a camera), see [Coordinate helpers](#coordinate-helpers).

1. Hold the hand flat and still (on a table, say) while `hand.rezero()` runs.
2. It records about 1.5 s of frames, retrying for up to 10 s until the hand is still enough.
3. From then on, every frame's `position_zeroed` and `quaternion_zeroed` (per finger) and `hand.orientation_zeroed` are
   relative to that pose: `position_zeroed` is how far the fingertip has moved since (in the hand frame), and
   `quaternion_zeroed` how far it has turned.

If it fails, it raises `RezeroError` with the reason (fewer than 3 fingers tracked during the hold, or the hand moved).
`hand.save_zero(path)` and `hand.load_zero(path)` keep a zero between sessions; `hand.clear_zero()` drops it.

## Sleep (idle)

- `hand.idle()` stops measuring at once; the tracker module's status light turns blue about 10 s later.
- `hand.wake()` or `hand.start()` brings the device back. The first ~150 ms of frames are warm-up (`valid=False`).
- The device also idles by itself 10 s after the last program stops using it.
- While you're connected, the SDK keeps the stream alive for you; it never wakes an idle device.

`hand.status()` reports whether the device is measuring (`"running"`, `"stopped"` or `"idle"`) and how long it has been
on.

## Two hands

Finger names always mean the hand's own fingers (`frame["index"]` is the index finger on either hand), and so do finger
numbers: 1 thumb, 2 index, 3 middle, 4 ring, 5 pinky on both hands (`finger.number`, `tarsio.FINGER_NUMBERS`).

A device whose hand is unknown (`hand.info.hand is None`) is treated as a right hand.

### Both hands on one clock (`HandPair`)

`tarsio.connect_both()` opens the right and left device and returns a `tarsio.HandPair` that keeps them on **one shared
clock**, so the two hands line up without you matching them yourself:

```python
import tarsio

pair = tarsio.connect_both()           # finds the right and the left device
for p in pair.frames():                # tarsio.PairFrame: both hands at one instant
    if p.both:                         # True when neither side is missing this step
        print(p.time_s, p["left"]["index"].position, p["right"]["index"].position)
```

- `pair.left` / `pair.right` are the underlying `tarsio.Hand`s; `pair.hands` maps `"left"`/`"right"` to the ones
  present.
- A `PairFrame` carries `time_s` (on the shared clock, the same clock recordings use), `skew_s` (how far apart the two
  hands' frames arrived, in seconds, left minus right — `None` with one hand), `both`, and `p["left"]` / `p["right"]` (or `.left` /
  `.right`), each a per-hand frame or `None`.
- `pair.frames(seconds=, count=, config=)` yields a pair per tick; `pair.latest()` gives the most recent pair without a
  loop. `pair.rezero()`, `pair.idle()` / `pair.wake()` and `pair.status()` act on both. `pair.close()` releases
  both ports (use it as a context manager).
- `connect_both()` takes `rate_hz=` and `start=` (as `tarsio.connect()`) and `require_both=True`, which raises
  `tarsio.HandNotFound` unless both are plugged in (`require_both=False` to use whichever is there).

To record both hands, see [Recording both hands](#recording-both-hands), below. See
[`examples/two_hands.py`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/examples/two_hands.py). (The shared clock is a `tarsio.ClockSync` under the hood; you rarely
need it directly.)

## Recording to a file

Save frames to a file that spreadsheets, pandas, MATLAB, R and other programs read:

```python
import tarsio

with tarsio.connect() as hand:
    hand.record("session.csv", seconds=30)       # blocks for 30 s; Ctrl+C stops early and keeps the file
```

- **The format** follows the file's suffix: `.csv` (comma-separated), `.tsv` / `.txt` (tab-separated), or `.jsonl`
  (JSON Lines — one JSON object per line, nested like `frame.to_dict()`). Or pass `format="csv"`.
- **The SDK writes a description next to the file**, in `session.csv.meta.json`: the device (`serial`, `hand`,
  `firmware`), when the session started, the frame count, the conventions, and every column with its unit and meaning.
- **Options:** `every=N` keeps every Nth frame (`every=8` ≈ 30 fps); `keep_invalid=True` keeps the ~150 ms of warm-up
  frames (dropped by default); `zeroed=True` adds the [re-zero](#re-zero) columns (the SDK adds them automatically once
  you've re-zeroed).

### Start and stop a recording in the background

`hand.start_recording(path)` returns at once and records in the background until `hand.stop_recording()`:

```python
import time
import tarsio

with tarsio.connect() as hand:
    rec = hand.start_recording("session.csv")    # every frame from now on goes to the file
    time.sleep(10)                               # ... your program carries on meanwhile
    meta = hand.stop_recording()                 # finishes the file and session.csv.meta.json
    print(rec.frames, "frames,", meta["duration_s"], "s saved to", rec.path)
```

A recording also stops on its own, and `rec.stop_reason` says which way:

| How it stops | `stop_reason` |
|---|---|
| `hand.stop_recording()` / `rec.stop()` | `"stopped"` |
| A timer: `start_recording(path, seconds=30)` | `"seconds"` |
| A frame count: `count=5000` | `"count"` |
| Disk nearly full: under 200 MB left (`min_free_mb=` to change) | `"disk full"` |

- **A full disk doesn't lose the take:** the recording stops itself and the file is finished and kept. A recording
  won't start with under 200 MB free (`tarsio.RecordingError`). The device stores nothing — frames go straight to the
  computer.
- **Know when it stopped:** `rec.running` is `False` once it has; `rec.wait()` blocks until then; or pass
  `on_stop=callback`.
- **One recording at a time per hand** (`hand.recording` is the one running, or `None`); starting another first raises
  `tarsio.RecordingError`. Frames from before `start_recording()` aren't saved.
- **Always stop it** (it writes the end of the file and the description). Closing the hand stops a running recording;
  so does a `recorder()` block, even on an error:

```python
with hand.recorder("session.tsv") as rec:        # start_recording() that stops when the block ends
    for frame in hand.frames(seconds=60):
        ...
print(rec.frames, "frames saved")
```

### Recording both hands

`tarsio.start_recording` (or `pair.start_recording` / `pair.record`) records several hands at once — **one file per
hand** by default, named after the file and the hand, all on one shared start time so a given instant is the same
`time_s` in every file and the hands line up row for row:

```python
import tarsio

with tarsio.connect(hand="left") as left, tarsio.connect(hand="right") as right:
    recs = tarsio.start_recording([left, right], "session.csv")   # session_left.csv and session_right.csv
    input("Recording both hands. Press Enter to stop ... ")
    recs.stop()                                  # stops every one still recording
```

It takes the same options as `start_recording` (`seconds=30`, `recs.wait()`). From the command line:
`tarsio record -o session.csv --hand both`.

**One combined file (for datasets).** For robot-learning datasets you often want one file per episode with both hands
on each line. `pair.record(..., combined=True)` (or `pair.start_recording(..., combined=True)`) writes a single **JSON
Lines** file (`.jsonl`), one synchronized timestep per line — `{"time_s", "unix_time", "skew_s", "left": {…}, "right":
{…}}`, each side nested like a single-hand JSON Lines line (or `null`). Read it back with
`tarsio.read_combined("episode.jsonl")`, which gives a `CombinedFile` (iterable of `PairFrame`s, with `.meta` and
`.pairs`). The per-hand files stay the default; `combined=True` is opt-in and SDK-only.

### Reading a file back

```python
import tarsio

f = tarsio.read("session.csv")                   # also .tsv, .txt and .jsonl
print(f.meta["device"], len(f), "frames")
for frame in f:                                  # the same Frame objects the device gives
    if frame["index"].tracked:
        print(frame.time_s, frame["index"].position)
```

Frames read from a file also have `time_s` (seconds since the session started, by the device's clock) and `unix_time`.
An untracked finger's `position` and `quaternion` are `None` (the file holds no pose for it). A file Tarsio Studio
exported can also give each finger's `joints_deg` and `joint_positions` (see [Joint angles](#joint-angles-and-datasets)).
Other programs read the file directly: `pandas.read_csv("session.csv")`,
`pandas.read_json("session.jsonl", lines=True)`, or `readtable("session.csv")` in MATLAB.

→ The full column list and file layout is in [**docs/file-format.md**](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/docs/file-format.md).

## Joint angles and datasets

For robot teleoperation and datasets you often want **joint angles** and **joint positions**, not just fingertip poses.
The hand has 20 joint angles — each finger has one abduction (sideways spread) joint and three flexion joints — and a
position for each joint and the fingertip:

```python
import tarsio

f = tarsio.read("studio_export.csv")[0]          # a frame that carries joint angles
if tarsio.has_joints(f):
    angles = tarsio.joint_angles(f)              # {("index", "mcp"): radians, ...}
    vector = tarsio.joint_vector(f)              # the 20 angles as one ordered tuple
    points = tarsio.joint_positions(f)           # {("index", "tip"): (x, y, z), ...} in the hand frame
```

**Joint angles are computed only in Tarsio Studio — the SDK never derives them.** They
are present only on frames from a **Tarsio Studio export** (and recordings of those), not on a live device frame (which
carries fingertip poses only); on a live frame these return `None` / `has_joints` is `False`. Angles are in radians by
default (`unit="deg"` for degrees). `joint_vector` follows `tarsio.JOINT_ORDER` / `tarsio.JOINT_NAMES` (`"thumb_abd"`,
`"thumb_cmc"`, `"thumb_mcp"`, `"thumb_ip"`, `"index_abd"`, …). `joint_positions` gives each joint and the fingertip in
the hand frame, for task-space work and your own retargeting.

To get them:

1. In Tarsio Studio, with the device on, click **Fit hand model…** beside the 3D hand and follow the steps. Do this once
   for each person who wears the device, on the computer you will export from: the hand model stays on that computer.
2. Record a session (**● Record**).
3. Click **Export recording…**, pick the recording, and check **Joint angles from the hand model** (and **Joint
   positions from the hand model** if you want them).
4. Read the exported file with `tarsio.read()`.

Without a hand model there is nothing to export them from: live frames, recordings made with the SDK or `tarsio record`,
and exports made on a computer with no hand model carry no joint angles, so `has_joints()` is `False` and the helpers
return `None`. Check `has_joints()` before you use them.

## Errors

All the SDK's errors subclass `tarsio.HandError` (a `RuntimeError`):

| Error | When |
|---|---|
| `tarsio.HandNotFound` | No device plugged in, none matches `hand=`/`serial=`, more than one is plugged in and you didn't say which, or the port can't be opened (another program, like Tarsio Studio, is using the device). |
| `tarsio.RezeroError` | A re-zero hold wasn't usable. The message says why. |
| `tarsio.RecordingError` | A recording can't start (already recording, or under 200 MB free). |
| `tarsio.HandError` | The device didn't answer, refused a command, or the USB link failed (e.g. it was unplugged). Or the device is newer than your SDK: the message says to update it (`pip install -U tarsio-sdk`). |

`hand.stats` counts the frames received, frames dropped on the link, damaged packets and callback errors.

## Platform notes and troubleshooting

- **Only one program can use the device at a time:** close Tarsio Studio, or anything else using it, first.
- **Windows:** the USB driver comes with Windows Update; the device shows up as a COM port.
- **macOS:** the built-in driver works; the device shows up as `/dev/cu.usbserial-*`.
- **Linux:** add yourself to the `dialout` group once (`sudo usermod -aG dialout $USER`, then log out and back in).
- **`ModuleNotFoundError: No module named 'tarsio'`** means the script ran with a different Python from the one the SDK
  is installed in. Run it with the environment's Python (`~/tarsio-env/bin/python script.py`, or
  `$HOME\tarsio-env\Scripts\python script.py` on Windows), or activate the environment first. In VS Code, pick that
  Python with **Python: Select Interpreter** (Ctrl+Shift+P → **Enter interpreter path…**) so the Run button uses it.

## Support

Email **tarsio.tech@outlook.com**. Please include the device's serial number, firmware and build (`tarsio info` prints
them), your operating system, and what you ran.

## Examples

With two devices plugged in, tell the single-hand examples which to use: `python examples/stream_poses.py right`
(or `left`).

- [`examples/stream_poses.py`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/examples/stream_poses.py): print the index fingertip and the hand's orientation.
- [`examples/rezero_and_idle.py`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/examples/rezero_and_idle.py): re-zero with the hand flat, print how far each finger
  has bent since, then idle.
- [`examples/two_hands.py`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/examples/two_hands.py): read a right and a left hand at once.
- [`examples/record_to_file.py`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/examples/record_to_file.py): save 10 seconds of frames to a CSV file and read it back.

## Documentation

- **Guides** (in [`docs/`](https://github.com/tarsio-official/Tarsio-SDK/tree/main/python/docs)): [coordinate frames](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/docs/coordinate-frames.md), [file format](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/docs/file-format.md),
  [glossary](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/docs/glossary.md).
- **Full API reference** (every class and function, from the docstrings): <https://tarsio-official.github.io/Tarsio-SDK/api/>.

## Citing

If you use the Tarsio SDK in your work, please cite it. GitHub's **"Cite this repository"** button (from
[`CITATION.cff`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/CITATION.cff)) gives APA and BibTeX; or:

> Tarsio Technology. *Tarsio Python SDK* (version 0.2.0). https://github.com/tarsio-official/Tarsio-SDK

## License

[MIT No Claude (MITNC-1.0)](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/LICENSE): the MIT license, except that it grants no rights to Anthropic, PBC, its affiliates, or the systems they run for their own benefit. Using the SDK with the tools you choose, for your own purposes, is covered as under MIT. Copies and changed versions must keep the license. Versions before 0.2.0 stay under the MIT license.

## Development

From the `python/` folder of a clone:

- Run the tests (no device needed): `python -m unittest discover -s tests`.
- Build the wheel: `python -m pip wheel . --no-deps -w dist`.
- Build the docs site locally: `pip install -e ".[docs]" && mkdocs serve` (see [`mkdocs.yml`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/mkdocs.yml)).
- Contributing: read [`CONTRIBUTING.md`](https://github.com/tarsio-official/Tarsio-SDK/blob/main/CONTRIBUTING.md) first. Contributions need a signed [Contributor License Agreement](https://github.com/tarsio-official/Tarsio-SDK/blob/main/CLA.md).
