"""Saving frames to files and reading them back: CSV, TSV or JSON Lines, with a description beside each file (the
format: export.py).

    with tarsio.connect() as hand:
        hand.record("session.csv", seconds=10)          # blocks while it records
        rec = hand.start_recording("long.tsv")          # records in the background until stop_recording()
        ...
        hand.stop_recording()
    recs = tarsio.start_recording([left, right], "both.csv")    # several hands at once, a file each; recs.stop()
    f = tarsio.read("session.csv")                      # f.meta, and f's frames as Frame objects
    tarsio.save(frames, "kept.jsonl")                   # frames you kept yourself
"""
from __future__ import annotations

import collections
import errno
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Iterable, Optional

from . import _protocol as P
from . import export as X
from .hand import RecordingError
from .types import FINGER_NAMES, FINGER_NUMBERS, Finger, Frame, HandOrientation

_FLAG_BITS = {"calibrated": P.HAND_F_CALIBRATED, "signal": P.HAND_F_SIGNAL, "fused": P.HAND_F_FUSED,
              "metal": P.HAND_F_METAL, "held": P.HAND_F_HELD, "no_imu": P.HAND_F_NO_IMU}


# A recording stops by itself when less than this is left on its disk (and doesn't start below it), so the computer
# itself never runs out: about 25 minutes of a CSV at the full frame rate.
MIN_FREE_MB = 200.0


def free_mb(path) -> Optional[float]:
    """Free space (MB) on the disk path is on (its nearest existing folder); None when it can't be told."""
    p = Path(path).resolve()
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free / 1e6
    except OSError:
        return None


class _DiskWatch:
    """Free space on a file's disk, looked at once a second at most: low() when below min_mb."""

    def __init__(self, path, min_mb: Optional[float]) -> None:
        self.path, self.min_mb, self._next = Path(path), min_mb, 0.0

    def low(self) -> bool:
        if not self.min_mb:
            return False
        now = time.monotonic()
        if now < self._next:
            return False
        self._next = now + 1.0
        free = free_mb(self.path)
        return free is not None and free < self.min_mb

    def refuse(self) -> None:
        """Raises RecordingError when the disk is already below the limit (before a recording starts)."""
        free = free_mb(self.path) if self.min_mb else None
        if free is not None and free < self.min_mb:
            raise RecordingError(f"only {free:.0f} MB free on the disk of {self.path} (a recording needs "
                                 f"{self.min_mb:.0f} MB): free some space or record somewhere else")


def _source() -> str:
    from . import __version__
    return f"Tarsio Python SDK {__version__}"


def device_details(info, accuracy: Optional[dict] = None) -> dict:
    """What a file's description says about the device (a HandInfo): its serial number, hand and firmware, and the
    fingertips' measured accuracy when the device has it (Hand._meta_accuracy: {finger: figures or None})."""
    if info is None:
        return {}
    out = {"serial": info.serial, "hand": info.hand, "firmware": info.firmware}
    if accuracy:
        out["accuracy"] = accuracy
    return out


def _meta_accuracy(hand) -> Optional[dict]:
    """The hand's accuracy for a file's description (None for an object that isn't a Hand, or has none)."""
    f = getattr(hand, "_meta_accuracy", None)
    return f() if callable(f) else None


def frame_dict(frame: Frame) -> dict:
    """A frame as the file format's nested dict (export.normalize's input)."""
    h = frame.hand
    out = {"counter": frame.counter, "device_time_us": frame.device_time_us, "valid": frame.valid,
           "dropped_before": frame.dropped_before, "button_held": frame.button_held,
           "button_presses": frame.button_presses,
           "hand": {"orientation": h.orientation, "still": h.still, "orientation_zeroed": h.orientation_zeroed},
           "fingers": {f.name: {"tracked": f.tracked, "position": f.position, "quaternion": f.quaternion,
                                "calibrated": f.calibrated, "signal": f.signal, "fused": f.fused, "metal": f.metal,
                                "held": f.held, "no_imu": f.no_imu, "position_zeroed": f.position_zeroed,
                                "quaternion_zeroed": f.quaternion_zeroed, "joints_deg": f.joints_deg,
                                "joint_positions": f.joint_positions}
                       for f in frame}}
    if frame.time_s is not None:
        out["time_s"] = frame.time_s
    if frame.unix_time is not None:
        out["unix_time"] = frame.unix_time
    return out


def _tup(v):
    return None if v is None else tuple(v)


def frame_from_dict(d: dict, hand: Optional[str] = None) -> Frame:
    """A frame read from a file (export.normalize's nested form) as a Frame. hand: "right" or "left" (unused; kept
    for callers). An untracked finger's position and quaternion are None (the file has none)."""
    fingers = collections.OrderedDict()
    given = d.get("fingers") or {}
    for n in FINGER_NAMES:
        f = given.get(n) or {}
        tracked = bool(f.get("tracked"))
        track = (P.HAND_F_VALID if tracked else 0) | sum(bit for k, bit in _FLAG_BITS.items() if f.get(k))
        j = f.get("joints_deg")
        jp = f.get("joint_positions")
        fingers[n] = Finger(name=n, number=FINGER_NUMBERS[n], position=_tup(f.get("position")),
                            quaternion=_tup(f.get("quaternion")), tracked=tracked, fused=bool(f.get("fused")),
                            calibrated=bool(f.get("calibrated")), signal=bool(f.get("signal")),
                            metal=bool(f.get("metal")), held=bool(f.get("held")), no_imu=bool(f.get("no_imu")),
                            position_zeroed=_tup(f.get("position_zeroed")),
                            quaternion_zeroed=_tup(f.get("quaternion_zeroed")), track=track,
                            joints_deg=dict(j) if j else None,
                            joint_positions={k: _tup(v) for k, v in jp.items()} if jp else None)
    h = d.get("hand") or {}
    t = d.get("time_s")
    return Frame(counter=int(d.get("counter") or 0), device_time_us=int(d.get("device_time_us") or 0),
                 host_time=float(t or 0.0), valid=bool(d.get("valid", True)), fingers=fingers,
                 hand=HandOrientation(orientation=_tup(h.get("orientation")), still=bool(h.get("still")),
                                      orientation_zeroed=_tup(h.get("orientation_zeroed"))),
                 button_held=bool(d.get("button_held")), button_presses=int(d.get("button_presses") or 0),
                 dropped_before=int(d.get("dropped_before") or 0), time_s=t, unix_time=d.get("unix_time"))


class FrameFile:
    """The frames of a file (tarsio.read): a list of Frame objects, with the file's description in .meta."""

    def __init__(self, path: Path, meta: dict, frames: list) -> None:
        self.path = path
        self.meta = meta                    # the description (export.read_meta; {} without one)
        self.frames = frames

    @property
    def hand(self) -> Optional[str]:
        return (self.meta.get("device") or {}).get("hand")

    def __len__(self) -> int:
        return len(self.frames)

    def __getitem__(self, i):
        return self.frames[i]

    def __iter__(self):
        return iter(self.frames)

    def __repr__(self) -> str:
        return f"<FrameFile {self.path.name}: {len(self.frames)} frames>"


def read(path, format: Optional[str] = None) -> FrameFile:
    """A frame file (CSV, TSV or JSON Lines; from the SDK or Tarsio Studio) as Frame objects. Each frame's time_s
    and unix_time are set; host_time is time_s."""
    meta = X.read_meta(path)
    hand = (meta.get("device") or {}).get("hand")
    return FrameFile(Path(path), meta, [frame_from_dict(d, hand) for d in X.iter_frames(path, format)])


def _start_unix(frame: Frame) -> float:
    """The Unix time a live frame arrived at (its host_time is time.monotonic()'s)."""
    return time.time() - (time.monotonic() - frame.host_time)


def save(frames: Iterable[Frame], path, format: Optional[str] = None, *, info=None, zeroed: bool = False,
         every: int = 1, keep_invalid: bool = False) -> dict:
    """Write frames (Frame objects: ones you kept from hand.frames(), or read from a file) to path. format: "csv",
    "tsv" or "jsonl" (default: by the suffix; .txt is tab-separated). info: the device's hand.info, for the
    description. zeroed: the re-zero columns too. every: keep every Nth frame. keep_invalid: keep the warm-up frames.
    Returns the description (also written beside the file)."""
    w = None
    try:
        for f in frames:
            if w is None:
                live = f.time_s is None
                w = X.Writer(path, format, zeroed=zeroed, joints=any(x.joints_deg is not None for x in f),
                             joint_positions=any(x.joint_positions is not None for x in f), every=every,
                             keep_invalid=keep_invalid,
                             start_unix=_start_unix(f) if live else None, device=device_details(info),
                             source=_source())
            w.write(frame_dict(f))
        if w is None:
            w = X.Writer(path, format, zeroed=zeroed, device=device_details(info), source=_source())
    finally:
        meta = w.close() if w is not None else None
    return meta


_TICK = object()                     # (the writer thread's once-a-half-second look at the timer and the disk)


class Recorder:
    """Records a hand's frames to a file in the background (hand.start_recording()), on a thread of its own, until
    stop() (or hand.stop_recording(), or the end of a with block), or by itself after seconds or count frames, or when
    less than min_free_mb is left on the file's disk. Either way the file and its description are finished.

    .frames: how many it has written. .running: still recording. .stop_reason, once stopped: "stopped" (stop()),
    "seconds", "count", "disk full", or "error" (a write failed: stop() raises it). wait() blocks until it stops.
    on_stop(recorder) is called once it has stopped by itself or by stop(), on the recorder's thread (keep it quick)."""

    def __init__(self, hand, path, format: Optional[str] = None, *, zeroed: Optional[bool] = None, every: int = 1,
                 keep_invalid: bool = False, seconds: Optional[float] = None, count: Optional[int] = None,
                 min_free_mb: Optional[float] = MIN_FREE_MB, on_stop=None, epoch: Optional[float] = None) -> None:
        self._disk = _DiskWatch(path, min_free_mb)
        self._disk.refuse()
        zeroed = hand.zero is not None if zeroed is None else bool(zeroed)
        self._w = X.Writer(path, format, zeroed=zeroed, every=every, keep_invalid=keep_invalid,
                           device=device_details(hand.info, _meta_accuracy(hand)), source=_source())
        # epoch: a shared host-clock (time.monotonic) reference so several hands recorded together land on ONE
        # timeline. When set, each frame's time_s is its host_time minus the epoch (the same for every hand), instead
        # of each file's own device clock. tarsio.start_recording() / HandPair.record() pass one epoch to every hand.
        self._epoch = epoch
        if epoch is not None:
            self._w.start_unix = time.time() - (time.monotonic() - epoch)   # the shared start, as Unix time
        self.path = self._w.path
        self._hand = hand
        self._seconds, self._count = seconds, count
        self._t_end = None if seconds is None else time.monotonic() + float(seconds)
        self._on_stop = on_stop
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._error: Optional[BaseException] = None
        self._meta = None
        self.stop_reason: Optional[str] = None
        self._remove = hand.on_frame(self._q.put)
        self._thread = threading.Thread(target=self._run, name="tarsio-recorder", daemon=True)
        self._thread.start()

    @property
    def frames(self) -> int:
        return self._w.frames

    @property
    def running(self) -> bool:
        return not self._done.is_set()

    @property
    def meta(self) -> Optional[dict]:
        """The file's description once stopped (also written beside the file), None while it records."""
        return self._meta

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Block until it stops (seconds, count, a full disk, or stop() from another thread); False on timeout."""
        return self._done.wait(timeout)

    def _run(self) -> None:
        while True:
            try:
                f = self._q.get(timeout=0.5)
            except queue.Empty:
                f = _TICK
            if f is None:                                    # stop(): what came before it is written
                self._finish("stopped")
                return
            if self._t_end is not None and time.monotonic() >= self._t_end:
                self._finish("seconds")
                return
            if self._disk.low():
                self._finish("disk full")
                return
            if f is _TICK:
                continue
            try:
                if self._epoch is not None:
                    ts = f.host_time - self._epoch
                    d = frame_dict(f)
                    d["time_s"] = ts
                    d["unix_time"] = None if self._w.start_unix is None else self._w.start_unix + ts
                    self._w.write(d)
                else:
                    if self._w.start_unix is None:
                        self._w.start_unix = _start_unix(f)
                    self._w.write(frame_dict(f))
            except OSError as e:
                if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
                    self._finish("disk full")
                else:
                    self._error = e
                    self._finish("error")
                return
            except Exception as e:  # noqa: BLE001 (raised by stop())
                self._error = e
                self._finish("error")
                return
            if self._count is not None and self._w.frames >= self._count:
                self._finish("count")
                return

    def _finish(self, reason: str) -> None:
        with self._lock:
            if self._done.is_set():
                return
            self._remove()
            self._w.details["stop_reason"] = reason
            try:
                self._meta = self._w.close()
            except OSError as e:                             # (a disk too full for the description)
                if self._error is None and reason != "disk full":
                    self._error = e
            self.stop_reason = reason
            if getattr(self._hand, "_recording", None) is self:
                self._hand._recording = None
            self._done.set()
        if self._on_stop is not None:
            try:
                self._on_stop(self)
            except Exception:  # noqa: BLE001 (the caller's)
                pass

    def stop(self) -> Optional[dict]:
        """Stop recording (if it hasn't stopped by itself), finish the file and its description; returns the
        description. Raises what went wrong while writing (stop_reason "error"); a full disk only stops it."""
        if not self._done.is_set():
            self._remove()                                   # (no frame after the stop)
            self._q.put(None)
            self._thread.join()
        if self._error is not None:
            raise self._error
        return self._meta

    def __enter__(self) -> "Recorder":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


class Recordings(dict):
    """Several hands recording at once (tarsio.start_recording): hand name -> its Recorder. stop() stops them all;
    recs["left"].stop() or the hand's stop_recording() stops one."""

    def stop(self) -> dict:
        """Stop every one still recording; returns each file's description by hand. Raises the first error."""
        out, first = {}, None
        for name, rec in self.items():
            try:
                out[name] = rec.stop()
            except Exception as e:  # noqa: BLE001 (the others still stop)
                first = first or e
        if first is not None:
            raise first
        return out

    @property
    def running(self) -> bool:
        """Any of them still recording."""
        return any(r.running for r in self.values())

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Block until every one has stopped; False on timeout."""
        t_end = None if timeout is None else time.monotonic() + timeout
        for r in self.values():
            if not r.wait(None if t_end is None else max(0.0, t_end - time.monotonic())):
                return False
        return True

    def __enter__(self) -> "Recordings":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


def _hand_name(hand, taken) -> str:
    name = (hand.info.hand if hand.info is not None else None) or (hand.info.serial if hand.info is not None else "hand")
    k, base = 2, name
    while name in taken:
        name, k = f"{base}{k}", k + 1
    return name


def start_recording(hands, path, format: Optional[str] = None, *, epoch: Optional[float] = None, **kw) -> Recordings:
    """Start recording several hands at once, a file each, named after path and the hand: session.csv gives
    session_left.csv and session_right.csv. The files share ONE clock (the computer's, from a common start), so a
    given instant has the same time_s in every file: match the hands' rows by time_s. kw: as
    hand.start_recording's (seconds, count, every, min_free_mb, ...). Returns a Recordings: .stop() stops them all, recs["left"] is one of them. If one can't
    start, the ones already started stop and the error is raised."""
    p = Path(path)
    if epoch is None:
        epoch = time.monotonic()
    recs = Recordings()
    try:
        for hand in hands:
            name = _hand_name(hand, recs)
            recs[name] = hand.start_recording(p.with_name(f"{p.stem}_{name}{p.suffix}"), format, epoch=epoch, **kw)
    except BaseException:
        for r in recs.values():
            try:
                r.stop()
            except Exception:  # noqa: BLE001 (the first error is the one raised)
                pass
        raise
    return recs
