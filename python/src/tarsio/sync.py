"""One global clock for several devices.

Each device has its own free-running microsecond clock (`frame.device_time_us`, which wraps about every 71 minutes),
started when it began measuring, so two devices' clocks don't line up. But every frame also carries `frame.host_time`
-- `time.monotonic()` on this computer when the frame arrived -- and that IS one clock, shared by every device plugged
into the same machine. The global timeline here is that host clock, measured from a session epoch you choose.

`ClockSync` maps each device's own clock onto the global timeline (so a device timestamp becomes comparable across
devices) and reports how far apart two devices' sampling sits (`skew`). HandPair builds one for you; you rarely need
this directly.

    clk = tarsio.sync([left, right])              # sample a moment of both, build the mapping
    clk.global_time(left_frame)                   # the frame's time on the shared line (seconds, from the epoch)
    clk.skew("left", "right")                     # how far the two devices' clocks sit apart (seconds)
"""
from __future__ import annotations

import collections
import statistics
import time
from typing import Optional

WRAP_US = 1 << 32                      # the device clock wraps here (~71.6 min); as export.WRAP_US


class ClockSync:
    """Maps each device's clock onto one shared timeline: the computer's (time.monotonic()), counted from epoch.

    Feed it frames with observe(hand_id, frame); it keeps a robust (median) estimate of each device's offset from the
    host clock. global_time() then places any of that device's frames on the shared line, and skew() says how far two
    devices' clocks sit apart on it. epoch: the zero of the global timeline (default: when the ClockSync was made)."""

    def __init__(self, epoch: Optional[float] = None, window: int = 240) -> None:
        self.epoch = time.monotonic() if epoch is None else float(epoch)
        self._window = window
        self._h: dict = {}             # hand_id -> {offsets: deque, last_us, wraps}

    def _state(self, hand_id):
        return self._h.setdefault(hand_id, {"offsets": collections.deque(maxlen=self._window),
                                            "last_us": None, "wraps": 0})

    @staticmethod
    def _unwrap(state, us: int) -> float:
        """The device clock in seconds, unwrapped (frames must be fed in order). Mutates state's wrap count."""
        if state["last_us"] is not None and us < state["last_us"] - (1 << 31):
            state["wraps"] += 1
        state["last_us"] = us
        return (us + state["wraps"] * WRAP_US) / 1e6

    def observe(self, hand_id, frame) -> float:
        """Record a frame for hand_id and return its time on the global line (seconds from the epoch)."""
        s = self._state(hand_id)
        dev_s = self._unwrap(s, frame.device_time_us)
        s["offsets"].append(frame.host_time - dev_s)       # host_time = device_s + offset
        return frame.host_time - self.epoch

    def offset(self, hand_id) -> Optional[float]:
        """The estimated offset host_time - device_seconds for a device (median of what's been seen), or None."""
        o = self._h.get(hand_id, {}).get("offsets")
        return statistics.median(o) if o else None

    def global_time(self, hand_id, frame) -> Optional[float]:
        """A frame's time on the global line from the device clock + the estimated offset (seconds from the epoch);
        steadier than host_time alone because it's the device's own clock. None until the device has been observed."""
        off = self.offset(hand_id)
        if off is None:
            return None
        s = self._h[hand_id]
        base = s["last_us"] if s["last_us"] is not None else frame.device_time_us
        wraps = s["wraps"] + (1 if frame.device_time_us < base - (1 << 31) else 0)
        dev_s = (frame.device_time_us + wraps * WRAP_US) / 1e6
        return dev_s + off - self.epoch

    def skew(self, a, b) -> Optional[float]:
        """How far two devices' clocks sit apart on the global line (seconds): offset(a) - offset(b). Near 0 means they
        sample in step; a large or growing value means their clocks drift relative to each other. None if either is
        unseen."""
        oa, ob = self.offset(a), self.offset(b)
        return None if oa is None or ob is None else oa - ob

    def seen(self) -> list:
        """The hand ids observed so far."""
        return list(self._h)


def sync(hands, seconds: float = 0.3, epoch: Optional[float] = None) -> ClockSync:
    """Build a ClockSync by sampling a moment of each hand. hands: Hand objects (or (id, Hand) pairs to name them;
    by default each hand's info.hand, then its serial number). Returns a ClockSync ready for global_time() / skew()."""
    clk = ClockSync(epoch=epoch)
    pairs = []
    taken = set()
    for h in hands:
        if isinstance(h, tuple):
            hid, hand = h
        else:
            hand = h
            hid = (hand.info.hand if hand.info is not None else None) or (hand.info.serial if hand.info is not None
                                                                          else f"hand{len(pairs)}")
            while hid in taken:
                hid = f"{hid}*"
        taken.add(hid)
        pairs.append((hid, hand))
    for hid, hand in pairs:
        for f in hand.frames(seconds=seconds):
            clk.observe(hid, f)
    return clk
