# Coordinate frames and conventions

How the Tarsio device sees the hand, in full. The [README](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#coordinate-frames) has the summary; this is the
exact reference.

The device measures each fingertip relative to the **back of the hand**: a fingertip sensor sits on each nail, and the
tracker module sits on the back of the hand. Three coordinate frames follow from that. All of them are right-handed
(x × y = z), on both hands.

![The hand frame and a fingertip frame, seen from the back of a right hand and from the thumb side](axes.png)

## The hand frame: where the fingertips are

The hand frame is fixed to the tracker module on the back of the hand. Finger positions and orientations are given in it, so
they describe the fingers relative to the hand: they change when a finger bends or spreads, not when the whole hand
moves or turns. Tarsio Studio calls it the hand frame too.

| Axis | Points |
|---|---|
| origin | A fixed point inside the device, roughly above the knuckles. Every position is measured from it. |
| +x | Across the hand: toward the **thumb** on a right hand, toward the **little finger** on a left hand. |
| +y | Toward the **wrist**. Straight fingers point along −y, so fingertips have negative y. |
| +z | Out of the **back of the hand**. Flat fingertips sit a little below the tracker module, at negative z. |

With a right hand held flat, the fingertips read roughly (a left hand reads the same with x negated; hands and fittings
differ by a centimeter or two):

| Finger | x (m) | y (m) | z (m) |
|---|---|---|---|
| index | 0.01 | −0.10 | −0.03 |
| pinky | −0.04 | −0.06 | −0.02 |
| thumb | 0.05 | −0.06 | −0.03 |

## The fingertip frame: how each fingertip is turned

Each fingertip sensor has its own frame, fixed to it on the nail:

| Axis | Points |
|---|---|
| +x | Along the finger, back toward the **knuckle**. The fingertip points along −x. |
| +y | Across the nail: toward the little finger on a right hand, toward the thumb on a left hand. |
| +z | Out of the **nail**. |

`finger.quaternion` turns the fingertip frame into the hand frame.

With the hand flat and a finger straight, a finger's quaternion is about `(0.71, 0, 0, 0.71)`: a 90° turn about z, which
puts the fingertip's +x along the hand's +y and its +y along the hand's −x.

A real nail isn't flat or square to its finger, so expect a straight finger to read up to about 15° from that ideal. The
thumb's nail faces partly sideways, so its frame is also turned about the thumb's length (typically by about 50°).

## The world frame: how the whole hand is turned

`frame.hand.orientation` turns the hand frame into a world frame that is level with the ground:

| Axis | Points |
|---|---|
| +z | Straight up. |
| +x, +y | Level. When the device starts measuring they point where the hand frame's +x and +y pointed, tipped to level; after that they stay fixed in the room. (The heading can drift slowly over a long session.) |

To place a fingertip in the room, turn its position by the hand's orientation. `frame.world_position("index")` does this
for you (returning `None` when the finger isn't tracked or the hand has no orientation yet), `frame.world_positions()`
gives all five, and `frame.world_quaternion("index")` is the fingertip's orientation in the world frame. See
[Coordinate helpers](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#coordinate-helpers) for the rest.

## Units and conventions

- Positions are in **meters**.
- Rotations are unit **quaternions `(w, x, y, z)`**, `w` first.
- `finger.quaternion` turns the fingertip frame into the hand frame: `v_hand = R(q) · v_fingertip`.
- `finger.matrix` is the same rotation as a 3×3 matrix (three row tuples), so that `v_hand = matrix · v_finger`. Its
  columns are the fingertip's +x, +y and +z axes, written in the hand frame.
- `hand.orientation` turns the hand frame into the world frame.

## Matching Tarsio Studio's yaw / pitch / roll

Tarsio Studio shows each fingertip's position in millimeters and its orientation as **yaw, pitch and roll** in degrees,
with `R = Rz(yaw) · Ry(pitch) · Rx(roll)`: a turn of yaw about z, then pitch about the new y, then roll about the new x.
To get the same angles from the SDK:

```python
import math

def studio_angles(q):
    """(yaw, pitch, roll) in degrees, as Tarsio Studio shows them: R = Rz(yaw) Ry(pitch) Rx(roll)."""
    w, x, y, z = q
    yaw = math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, 2 * (w * y - x * z)))))
    roll = math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
    return yaw, pitch, roll
```

`tarsio.transforms.to_euler` returns `(roll, pitch, yaw)` in the same convention.

To work in a frame of your own (the room, a robot base, a camera), use a `Transform` ([Coordinate helpers](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#coordinate-helpers)).
To report a point on your own fingertip mount (a pad, a tool tip) instead of the sensor's reference point, see
[Defining your own origin](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#defining-your-own-origin).
[Re-zero](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#re-zero) is something else: it adds `_zeroed` fields relative to a hand pose you chose, such as the hand
lying flat, and leaves these frames and the fingertip poses as they are.
