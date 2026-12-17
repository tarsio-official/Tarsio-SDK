"""Both hands at once: a right-hand and a left-hand device on one shared clock. Prints each index fingertip's position
(mm, in its hand's frame) ten times a second for 10 seconds, with the two hands lined up to the same instant.

`tarsio.connect_both()` opens both devices and returns a `tarsio.HandPair`. Each `tarsio.PairFrame` it yields holds
both hands at one timestep, so you don't wrap or align the two streams yourself. To record both hands at once, use
`pair.record("session.csv", seconds=10)` (one file per hand, clock-aligned) or
`pair.record("episode.jsonl", combined=True)` (one combined file for datasets)."""
import sys

import tarsio


def mm(finger):
    return " ".join(f"{1000 * c:7.1f}" for c in finger.position) if finger and finger.tracked else "  (not tracked)      "


try:
    pair = tarsio.connect_both()
except tarsio.HandError as e:
    sys.exit(f"tarsio: {e}")

with pair:
    # seconds=10 stops after 10 s; max_rate_hz=10 delivers ten pairs a second (the devices keep their full rate).
    for p in pair.frames(seconds=10, config=tarsio.SubscriptionConfig(max_rate_hz=10)):
        r = p["right"]["index"] if p.right else None
        l = p["left"]["index"] if p.left else None
        print(f"{p.time_s:6.2f}s  right index mm: {mm(r)}    left index mm: {mm(l)}")
