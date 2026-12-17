"""One file for a both-hands session (opt-in, for robot-learning datasets).

tarsio.start_recording() and HandPair.record() write a file *per hand* by default, which every existing tool reads.
For a dataset you often want one file per episode with both hands on each line. combined=True writes that: a single
JSON Lines file, one synchronized timestep per line --

    {"time_s": 0.0042, "unix_time": 1.79e9, "skew_s": 0.0008, "left": {<frame>}, "right": {<frame>}}

-- where each <frame> is nested exactly like a single-hand JSON Lines line (export.normalize), and a side is null when
that hand has no frame for the timestep. Each line follows a frame of the left hand (the right hand's when only it
is connected), on the shared clock (time_s); the other hand is its most recent frame, skew_s seconds apart. Like the
per-hand files, warm-up frames (valid = false) are left out unless keep_invalid=True.

This is an SDK-only format (schema "tarsio-frames-combined"); it does not touch the per-hand file format that Tarsio
Studio shares. Read it back with tarsio.read_combined(path).
"""
from __future__ import annotations

import errno
import json
import os
import queue
import threading
import time
from pathlib import Path
from typing import Optional

from . import export as X
from . import files as F
from .hand import RecordingError
from .pair import PairFrame
from .types import Frame

SCHEMA = "tarsio-frames-combined"
SCHEMA_VERSION = 1


def _side_dict(frame: Optional[Frame], zeroed: bool) -> Optional[dict]:
    """A hand's frame as a combined line holds it: the single-hand JSON Lines nested form, minus the per-side time
    (the line's time_s is shared). None when the hand has no frame this timestep."""
    if frame is None:
        return None
    d = X.normalize(F.frame_dict(frame), zeroed=zeroed)
    d.pop("time_s", None)
    d.pop("unix_time", None)
    return d


class CombinedWriter:
    """Writes both-hands timesteps to one JSON Lines file, and its description beside it (export.meta_path). The two
    hands share one clock: time_s is the primary frame's host_time minus epoch, the same reference for every line."""

    def __init__(self, path, pair, *, zeroed: Optional[bool] = None, epoch: Optional[float] = None,
                 meta: bool = True) -> None:
        self.path = Path(path)
        suffix = self.path.suffix.lower()
        if suffix not in (".jsonl", ".ndjson"):
            raise ValueError(f"a combined session file is JSON Lines: name it .jsonl (got {self.path.name!r})")
        self._pair = pair
        self._epoch = pair.epoch if epoch is None else epoch
        any_zero = any(h.zero is not None for h in pair.hands.values())
        self.zeroed = any_zero if zeroed is None else bool(zeroed)
        self._start_unix = time.time() - (time.monotonic() - self._epoch)
        self.frames = 0                    # timesteps written
        self._t_first = self._t_last = None
        self._meta_on = bool(meta)
        self.meta: Optional[dict] = None
        self._fh = open(self.path, "w", encoding="utf-8", newline="")
        self.details: dict = {}
        if self._meta_on:
            self._write_meta(complete=False)

    def write(self, pf: PairFrame) -> None:
        if self._fh is None:
            raise ValueError("the file is closed")
        line = {"time_s": round(pf.time_s, X.T_DIGITS), "unix_time": round(self._start_unix + pf.time_s, X.T_DIGITS),
                "skew_s": None if pf.skew_s is None else round(pf.skew_s, X.T_DIGITS),
                "left": _side_dict(pf.left, self.zeroed), "right": _side_dict(pf.right, self.zeroed)}
        self._fh.write(json.dumps(line, separators=(",", ":")) + "\n")
        self.frames += 1
        if self._t_first is None:
            self._t_first = pf.time_s
        self._t_last = pf.time_s

    def close(self) -> Optional[dict]:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
            if self._meta_on:
                self._write_meta(complete=True)
        return self.meta

    def __enter__(self) -> "CombinedWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _write_meta(self, complete: bool) -> None:
        def when(t):
            return None if t is None else time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(t))
        dur = None if self._t_first is None else round(self._t_last - self._t_first, X.T_DIGITS)
        self.meta = {
            "schema": SCHEMA, "schema_version": SCHEMA_VERSION,
            "file": self.path.name, "format": "jsonl", "format_name": "JSON Lines (both hands per line)",
            "source": F._source(), "created": when(time.time()),
            "devices": {s: F.device_details(h.info) for s, h in self._pair.hands.items()},
            "start": when(self._start_unix), "start_unix": round(self._start_unix, 3),
            "frames": self.frames, "duration_s": dur, "complete": bool(complete),
            "layout": "one JSON object per line: time_s (s, shared clock), unix_time (s), skew_s (s, left.host - "
                      "right.host), left and right (each a frame nested like a single-hand JSON Lines line, or null).",
            "conventions": X.CONVENTIONS,
        }
        if self.details:
            self.meta["details"] = self.details
        mp = X.meta_path(self.path)
        tmp = Path(str(mp) + ".tmp")
        tmp.write_text(json.dumps(self.meta, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, mp)


_TICK = object()


class CombinedRecorder:
    """Records both hands to one JSON Lines file in the background (HandPair.start_recording(combined=True)), on a
    thread of its own, until stop() (or the end of a with block), or by itself after seconds / count timesteps, or when
    less than min_free_mb is left on the disk. One line per frame of the left hand (the right hand's when only it is
    connected), paired with the other hand's most recent frame. .frames, .running, .stop_reason, .wait() as
    files.Recorder."""

    def __init__(self, pair, path, *, zeroed: Optional[bool] = None, seconds: Optional[float] = None,
                 count: Optional[int] = None, min_free_mb: Optional[float] = F.MIN_FREE_MB, on_stop=None,
                 keep_invalid: bool = False) -> None:
        if not pair.hands:
            raise RecordingError("no hands connected to record")
        self._disk = F._DiskWatch(path, min_free_mb)
        self._disk.refuse()
        self._pair = pair
        self._w = CombinedWriter(path, pair, zeroed=zeroed)
        self.path = self._w.path
        self._count = count
        self._keep_invalid = keep_invalid
        self._t_end = None if seconds is None else time.monotonic() + float(seconds)
        self._on_stop = on_stop
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._error: Optional[BaseException] = None
        self._meta = None
        self.stop_reason: Optional[str] = None
        # the primary drives a timestep; the other side just updates its latest
        (primary, self._pside), (other, self._oside) = pair._primary()
        self._other = other
        self._removes = [primary.on_frame(lambda f: self._q.put(f))]
        self._thread = threading.Thread(target=self._run, name="tarsio-combined-recorder", daemon=True)
        self._thread.start()

    @property
    def frames(self) -> int:
        return self._w.frames

    @property
    def running(self) -> bool:
        return not self._done.is_set()

    @property
    def meta(self) -> Optional[dict]:
        return self._meta

    def wait(self, timeout: Optional[float] = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        while True:
            try:
                f = self._q.get(timeout=0.5)
            except queue.Empty:
                f = _TICK
            if f is None:
                self._finish("stopped")
                return
            if self._t_end is not None and time.monotonic() >= self._t_end:
                self._finish("seconds")
                return
            if self._disk.low():
                self._finish("disk full")
                return
            if f is _TICK or (not f.valid and not self._keep_invalid):
                continue
            try:
                self._w.write(self._pair._pair(f, self._pside, self._other, self._oside))
            except OSError as e:
                if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
                    self._finish("disk full")
                else:
                    self._error = e
                    self._finish("error")
                return
            except Exception as e:  # noqa: BLE001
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
            for r in self._removes:
                r()
            self._w.details["stop_reason"] = reason
            try:
                self._meta = self._w.close()
            except OSError as e:
                if self._error is None and reason != "disk full":
                    self._error = e
            self.stop_reason = reason
            self._done.set()
        if self._on_stop is not None:
            try:
                self._on_stop(self)
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> Optional[dict]:
        if not self._done.is_set():
            for r in self._removes:
                r()
            self._q.put(None)
            self._thread.join()
        if self._error is not None:
            raise self._error
        return self._meta

    def __enter__(self) -> "CombinedRecorder":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


class CombinedFile:
    """A both-hands session file read back (tarsio.read_combined): .meta (the description) and .pairs, a list of
    PairFrame (each with a left Frame, a right Frame -- either may be None -- time_s and skew_s). Iterable and indexable."""

    def __init__(self, path: Path, meta: dict, pairs: list) -> None:
        self.path = path
        self.meta = meta
        self.pairs = pairs

    def __len__(self) -> int:
        return len(self.pairs)

    def __getitem__(self, i):
        return self.pairs[i]

    def __iter__(self):
        return iter(self.pairs)

    def __repr__(self) -> str:
        return f"<CombinedFile {self.path.name}: {len(self.pairs)} timesteps>"


def read_combined(path) -> CombinedFile:
    """A both-hands session file (combined JSON Lines) as PairFrames. Each side is a Frame (its host_time is the line's
    time_s) or None."""
    path = Path(path)
    meta = X.read_meta(path)
    pairs = []
    with open(path, encoding="utf-8-sig") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                continue
            d = json.loads(raw)
            t = d.get("time_s")
            left = F.frame_from_dict(dict(d["left"], time_s=t), "left") if d.get("left") else None
            right = F.frame_from_dict(dict(d["right"], time_s=t), "right") if d.get("right") else None
            pairs.append(PairFrame(left=left, right=right, time_s=t, skew_s=d.get("skew_s")))
    return CombinedFile(path, meta, pairs)
