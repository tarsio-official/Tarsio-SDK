"""Both hands as one thing: connect, read aligned frames, and record them together on one clock.

    import tarsio

    with tarsio.connect_both() as hands:              # the left and the right device, found by themselves
        for pair in hands.frames(seconds=5):          # a left+right pair per tick, on one timeline
            if pair.both and pair.left["index"].tracked and pair.right["index"].tracked:
                print(pair.time_s, pair.left["index"].position, pair.right["index"].position)
        hands.rezero()                                # both hands
        hands.record("session.csv", seconds=10)       # session_left.csv + session_right.csv, time-aligned

Each device keeps its own clock, so the pair puts both hands on one shared clock (the computer's, from a session
epoch): every PairFrame and both recorded files carry the same time_s, so match the files' rows by time_s. You never
open two devices or line up their clocks yourself.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Iterator, Optional

from .hand import Hand, HandNotFound, connect
from .sync import ClockSync
from .types import Frame, SubscriptionConfig


@dataclass(frozen=True)
class PairFrame:
    """A left frame and a right frame on one timeline. A side is None when that hand isn't connected or has no frame
    yet. time_s: the pair's time on the shared clock (seconds since the pair connected). skew_s: how far apart the
    two hands' frames arrived, in seconds (left minus right), None with only one hand."""
    left: Optional[Frame]
    right: Optional[Frame]
    time_s: float
    skew_s: Optional[float] = None

    def __getitem__(self, side: str) -> Optional[Frame]:
        return self.left if side == "left" else self.right if side == "right" else None

    @property
    def both(self) -> bool:
        """Both hands have a frame in this pair."""
        return self.left is not None and self.right is not None


def connect_both(rate_hz: Optional[int] = None, *, start: bool = True, require_both: bool = True) -> "HandPair":
    """Open the left and the right device and return a HandPair. require_both: raise HandNotFound unless both are
    plugged in (False: take whichever is there). rate_hz / start: as tarsio.connect()."""
    left = right = None
    try:
        left = connect(hand="left", start=start, rate_hz=rate_hz)
    except HandNotFound:
        pass
    try:
        right = connect(hand="right", start=start, rate_hz=rate_hz)
    except HandNotFound:
        pass
    if require_both and (left is None or right is None):
        for h in (left, right):
            if h is not None:
                h.close()
        missing = " and ".join(s for s, h in (("left", left), ("right", right)) if h is None)
        raise HandNotFound(f"connect_both needs both hands: the {missing} hand isn't plugged in "
                           "(pass require_both=False to use just one)")
    if left is None and right is None:
        raise HandNotFound("no device found: plug in a Tarsio device (USB-C)")
    return HandPair(left, right)


class HandPair:
    """The left and the right device as one. Make it with tarsio.connect_both(). .left and .right are the two Hand
    objects (either may be None with require_both=False); .hands maps "left"/"right" to the ones present. Both hands
    share one clock that starts when the pair connects (.epoch, a time.monotonic() value; .clock, a ClockSync, places
    each device's frames on it), so frames() pairs them on one timeline and record() writes files with one time_s."""

    def __init__(self, left: Optional[Hand], right: Optional[Hand]) -> None:
        self.left = left
        self.right = right
        self.epoch = time.monotonic()
        self.clock = ClockSync(epoch=self.epoch)

    @property
    def hands(self) -> dict:
        """{"left": Hand, "right": Hand} for the hands that are connected."""
        return {s: h for s, h in (("left", self.left), ("right", self.right)) if h is not None}

    def _primary(self) -> tuple:
        """(primary hand & side, other hand & side): the primary drives the pairing (left when present)."""
        if self.left is not None:
            return (self.left, "left"), (self.right, "right")
        return (self.right, "right"), (self.left, "left")

    def _pair(self, pframe: Frame, pside: str, other: Optional[Hand], oside: str) -> PairFrame:
        self.clock.observe(pside, pframe)
        oframe = None
        if other is not None:
            try:
                oframe = other.latest(timeout=0.02)
            except Exception:  # noqa: BLE001 (other hand hasn't produced a frame yet)
                oframe = None
            if oframe is not None:
                self.clock.observe(oside, oframe)
        left, right = (pframe, oframe) if pside == "left" else (oframe, pframe)
        skew = None if left is None or right is None else left.host_time - right.host_time
        return PairFrame(left=left, right=right, time_s=pframe.host_time - self.epoch, skew_s=skew)

    def frames(self, seconds: Optional[float] = None, count: Optional[int] = None, timeout: float = 2.0,
               config: Optional[SubscriptionConfig] = None) -> Iterator[PairFrame]:
        """A PairFrame per tick: one per frame of the left hand (the right hand's when only it is connected), paired
        with the other hand's most recent frame (skew_s says how far apart they are), for seconds / count pairs or
        until the loop breaks. config: a SubscriptionConfig for the pairs (as Hand.frames)."""
        (primary, pside), (other, oside) = self._primary()
        for pframe in primary.frames(seconds=seconds, count=count, timeout=timeout, config=config):
            yield self._pair(pframe, pside, other, oside)

    def latest(self, timeout: float = 1.0) -> PairFrame:
        """The newest frame from each hand, on the shared clock."""
        (primary, pside), (other, oside) = self._primary()
        return self._pair(primary.latest(timeout=timeout), pside, other, oside)

    # ---- control (both hands) -------------------------------------------------------------------
    def rezero(self, **kw) -> dict:
        """Re-zero every connected hand (hold both flat and still). Returns {side: Zero}."""
        return {s: h.rezero(**kw) for s, h in self.hands.items()}

    def start(self, rate_hz: Optional[int] = None) -> None:
        """Start measuring and streaming on every connected hand (as Hand.start)."""
        for h in self.hands.values():
            h.start(rate_hz)

    def stop(self) -> None:
        """Stop streaming on every connected hand (as Hand.stop)."""
        for h in self.hands.values():
            h.stop()

    def idle(self) -> None:
        """Idle every connected hand now (as Hand.idle)."""
        for h in self.hands.values():
            h.idle()

    def wake(self) -> None:
        """Wake every connected hand (as Hand.wake)."""
        for h in self.hands.values():
            h.wake()

    def status(self) -> dict:
        """{side: Hand.status()} for every connected hand."""
        return {s: h.status() for s, h in self.hands.items()}

    def accuracy(self) -> dict:
        """{side: Hand.accuracy()} for every connected hand: each fingertip's accuracy, measured at its calibration."""
        return {s: h.accuracy() for s, h in self.hands.items()}

    # ---- recording (both hands, one clock) ------------------------------------------------------
    def start_recording(self, path, format: Optional[str] = None, *, combined: bool = False, **kw):
        """Record both hands in the background, sharing this pair's clock so the data is aligned. By default a file per
        hand (session_left.csv, session_right.csv) that every tool reads -- returns a Recordings (recs.stop() finishes
        them all). combined=True writes ONE JSON Lines file instead, both hands per line, for robot-learning datasets
        (path must be .jsonl) -- returns a CombinedRecorder (rec.stop() finishes it). kw: seconds, count, zeroed,
        min_free_mb (and, two-file only, every / keep_invalid)."""
        if combined:
            from . import combined as C
            return C.CombinedRecorder(self, path, **kw)
        from .files import start_recording as _start
        return _start(list(self.hands.values()), path, format, epoch=self.epoch, **kw)

    def record(self, path, format: Optional[str] = None, *, combined: bool = False, seconds: Optional[float] = None,
               count: Optional[int] = None, **kw):
        """Record both hands and block until done (seconds / count, Ctrl+C, or a full disk); the data shares this pair's
        clock. By default a file per hand -- returns {side: file description}. combined=True writes one JSON Lines file
        (.jsonl) with both hands per line (for datasets) -- returns that file's single description."""
        recs = self.start_recording(path, format, combined=combined, seconds=seconds, count=count, **kw)
        try:
            recs.wait()
        except KeyboardInterrupt:
            pass
        return recs.stop()

    # ---- lifetime ---------------------------------------------------------------------------------
    def close(self) -> None:
        """Close both hands (finishing any recording) and release their ports."""
        for h in (self.left, self.right):
            if h is not None:
                h.close()

    def __enter__(self) -> "HandPair":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"<HandPair left={self.left is not None} right={self.right is not None}>"
