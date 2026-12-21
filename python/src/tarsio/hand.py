"""The device client.

    import tarsio

    with tarsio.connect() as hand:           # the device's USB port is found by itself
        print(hand.info)                    # serial, firmware, hand
        for frame in hand.frames(seconds=5):
            print(frame["index"].position)
        hand.rezero()                       # hold the hand flat and still for ~1.5 s
        hand.idle()                         # the device stops measuring; frames stop until wake()
"""
from __future__ import annotations

import collections
import json
import queue
import struct
import threading
import time
from pathlib import Path
from typing import Callable, Iterator, Optional

from . import _protocol as P
from . import export as X
from ._math import qangle_deg, qconj, qmean, qmul, vmean, vnorm, vsub
from .types import (FINGER_NAMES, FINGER_NUMBERS, Accuracy, Finger, Frame, HandInfo, HandOrientation, SubscriptionConfig,
                    Zero, _wire_order)

BAUD = 3_000_000
USB_VID, USB_PID = 0x10C4, 0xEA60          # how the device shows up on USB


class _Sub:
    """One frames() consumer: a bounded queue (oldest dropped when full) and, optionally, a frame-rate cap."""
    __slots__ = ("q", "period", "last_t")

    def __init__(self, cfg: SubscriptionConfig) -> None:
        self.q: queue.Queue = queue.Queue(maxsize=max(1, cfg.capacity))
        self.period = (1.0 / cfg.max_rate_hz) if cfg.max_rate_hz else 0.0
        self.last_t: Optional[float] = None

    def wants(self, t: float) -> bool:
        """Whether this consumer should get the frame at time t (its rate cap, by the frame's host_time)."""
        if self.period and self.last_t is not None and (t - self.last_t) < self.period:
            return False
        self.last_t = t
        return True


class _Cb:
    """One on_frame() callback, with an optional frame-rate cap."""
    __slots__ = ("fn", "period", "last_t")

    def __init__(self, fn, cfg: Optional[SubscriptionConfig]) -> None:
        self.fn = fn
        self.period = (1.0 / cfg.max_rate_hz) if (cfg and cfg.max_rate_hz) else 0.0
        self.last_t: Optional[float] = None

    def wants(self, t: float) -> bool:
        if self.period and self.last_t is not None and (t - self.last_t) < self.period:
            return False
        self.last_t = t
        return True


class HandError(RuntimeError):
    """The device didn't answer, refused a command, or the link failed."""


class HandNotFound(HandError):
    """No device (or not the one asked for) is plugged in."""


class RecordingError(HandError):
    """A recording couldn't start: the hand already records, or its disk has too little free space."""


class RezeroError(HandError):
    """The re-zero hold wasn't usable (too few fingers tracked, or the hand moved)."""


class _NewerDevice(HandError):
    """The device sends data this SDK can't read: the device is newer than the SDK."""


_NEWER = ("the device sends data this version of the Tarsio SDK can't read (the device is newer than the SDK): "
          "update it with  pip install -U tarsio-sdk")


def find_ports() -> list:
    """Serial ports that look like a Tarsio device, sorted."""
    from serial.tools import list_ports
    return sorted(p.device for p in list_ports.comports() if p.vid == USB_VID and p.pid == USB_PID)


def _open_serial(port: str):
    import serial
    # exclusive: on Linux and macOS a port another Hand already holds then fails to open instead of being shared
    try:
        return serial.Serial(port, BAUD, timeout=0.05, rtscts=True, exclusive=True)
    except OSError as e:                # serial.SerialException is one: a HandError, like the SDK's other errors
        raise HandNotFound(_open_error(port, e)) from e


def _open_error(port: str, e: Exception) -> str:
    """Why a port didn't open, and what to do: another program holding it (Windows says "Access is denied", Linux and
    macOS "Could not exclusively lock port"), or no access to it on Linux."""
    msg = str(e)
    low = msg.lower()
    if any(w in low for w in ("access is denied", "exclusively lock", "resource busy")):
        hint = "another program, like Tarsio Studio, is using the device: close it and try again"
    elif "permission denied" in low:
        hint = "your user doesn't have access to the serial port"
    else:
        hint = "is the device plugged in?"
    return f"{port}: can't open it ({hint}; {msg})"


def _same_serial(a: str, b: str) -> bool:
    return a.replace("-", "").upper() == b.replace("-", "").strip().upper()


def connect(port: Optional[str] = None, *, hand: Optional[str] = None, serial: Optional[str] = None,
            start: bool = True, rate_hz: Optional[int] = None) -> "Hand":
    """Open a device. port: a serial port name; by default the plugged-in device. With two devices plugged in, pick one
    with hand="left" / "right" or its serial number. start: begin streaming at once. rate_hz: the most frames per second the
    device sends (default: every frame it makes, about 238 a second)."""
    if port is not None:
        return Hand(_open_serial(port), port=port, start=start, rate_hz=rate_hz)
    ports = find_ports()
    if not ports:
        raise HandNotFound("no device found: plug it in (USB-C); on Linux your user needs access to the serial port")
    found, errors, newer = [], [], []
    for p in ports:                     # only ports where a Tarsio device answers count
        try:
            dev = Hand(_open_serial(p), port=p, start=False, rate_hz=rate_hz)
        except _NewerDevice:
            newer.append(p)
            continue
        except Exception as e:  # noqa: BLE001 (busy port, another kind of device, ...)
            errors.append(str(e) if str(e).startswith(p) else f"{p}: {e}")
            continue
        if (hand is None or dev.info.hand == hand) and (serial is None or _same_serial(dev.info.serial, serial)):
            found.append(dev)
        else:
            dev.close()
    if len(found) > 1:
        names = ", ".join(d.info.port for d in found)
        for d in found:
            d.close()
        raise HandNotFound(f"{len(found)} devices plugged in ({names}): pass hand=, serial= or port=")
    if not found and newer:
        raise _NewerDevice(f"{', '.join(newer)}: {_NEWER}")
    if not found:
        want = " ".join(x for x in (f"hand={hand}" if hand else "", f"serial={serial}" if serial else "") if x)
        raise HandNotFound((f"no device with {want} on " if want else "no device answered on ") + ", ".join(ports)
                           + (f" ({'; '.join(errors)})" if errors else ""))
    dev = found[0]
    if start:
        try:
            dev.start()
        except BaseException:
            dev.close()
            raise
    return dev


_COMMANDS = {P.T_PING: "ping", P.T_INFO: "device info", P.T_STREAM: "streaming on/off",
             P.T_STATUS: "status", P.T_MEASURE: "measuring on/off", P.T_ACCURACY: "accuracy"}


def _hand_from_fw(fw: int) -> Optional[str]:
    """The hand from the firmware version's top byte: 1 right, 2 left (0: an older firmware, a right hand)."""
    return {0: "right", 1: "right", 2: "left"}.get((fw >> 24) & 0xFF)


class Hand:
    """A connection to one Tarsio device. Make one with tarsio.connect(), and use it in a with block (or call close())
    to release the port.

    Attributes:
        info: the device's identity (a HandInfo: port, serial, firmware, hand, build).
        streaming: whether frames are streaming.
        stats: counts since connecting: frames received, frames dropped on the link, damaged link frames
            (crc_errors), and on_frame() callbacks that raised.
    """

    def __init__(self, transport, *, port: str = "", start: bool = True, rate_hz: Optional[int] = None) -> None:
        self._t = transport
        self._dec = P.Decoder()
        self._wlock = threading.Lock()
        self._lock = threading.Lock()
        self._seq = 0
        self._pending: dict = {}
        self._subs: list = []           # _Sub, for frames()
        self._callbacks: list = []      # _Cb, for on_frame()
        self._latest: Optional[Frame] = None
        self._latest_cv = threading.Condition()
        self._zero: Optional[Zero] = None
        self._recording = None                  # the recording start_recording() started (files.Recorder)
        self._accuracy: Optional[dict] = None   # accuracy()'s answer, read once per connection
        self._last_counter: Optional[int] = None
        self._stop = threading.Event()
        self._error: Optional[BaseException] = None
        self._unknown_at: Optional[float] = None    # when a frame this SDK can't read last came (a newer device)
        self.rate_hz = None if rate_hz is None else int(rate_hz)
        self.streaming = False
        self.stats = {"frames": 0, "dropped": 0, "crc_errors": 0, "callback_errors": 0}
        self._wire = _wire_order(None)          # until the device says its hand
        self._io = threading.Thread(target=self._read_loop, name="tarsio-io", daemon=True)
        self._ka = threading.Thread(target=self._keepalive, name="tarsio-keepalive", daemon=True)
        self._io.start()
        try:
            raw = P.parse_info(self._request(P.T_INFO))
        except Exception:
            newer = self._dec.newer
            self.close()
            if newer:                   # it answered, in a link format this SDK doesn't know
                raise _NewerDevice(_NEWER) from None
            raise
        if raw["mode"] != P.MODE_READY:
            self.close()
            raise HandError(f"{port or 'the device'} isn't ready: unplug it and plug it back in "
                            "(if it stays this way, contact tarsio.tech@outlook.com)")
        fw = raw["fw_version"]
        self.info = HandInfo(port=port, serial=raw["serial"], firmware=f"{(fw >> 16) & 0xFF}.{(fw >> 8) & 0xFF}.{fw & 0xFF}",
                              hand=_hand_from_fw(fw), build=raw["build"])
        # the fingers' names in the order the device sends them: by hand
        self._wire = _wire_order(self.info.hand)
        self._ka.start()
        if start:
            try:
                self.start()
            except BaseException:
                self.close()
                raise

    # ---- control --------------------------------------------------------------------------------
    def start(self, rate_hz: Optional[int] = None) -> None:
        """Start measuring (waking the device if idle) and start streaming. rate_hz: as connect(); without it the rate
        set before stays (start(rate_hz=1000) goes back to every frame the device makes)."""
        if rate_hz is not None:
            self.rate_hz = int(rate_hz)
        try:
            self._request(P.T_MEASURE, b"\x01")
        except HandError as e:
            raise HandError(f"the device refused to start measuring ({e}): check the USB-C power") from e
        self._last_counter = None
        self._request(P.T_STREAM, P.stream_request(P.STREAM_ON, max(1, min(1000, self.rate_hz or 1000))))
        self.streaming = True

    def stop(self) -> None:
        """Stop streaming. The device keeps measuring, and idles by itself about 10 s after the last program stops
        using it."""
        self._request(P.T_STREAM, P.stream_request(P.STREAM_OFF, 0))
        self.streaming = False

    def idle(self) -> None:
        """Idle the device now: streaming and measuring stop (the status LED turns blue about 10 s later).
        wake() or start() brings it back."""
        self.stop()
        self._request(P.T_MEASURE, b"\x00")

    def wake(self) -> None:
        """Out of idle: the same as start() (about 150 ms of warm-up frames come first, valid=False)."""
        self.start()

    def status(self) -> dict:
        """{"uptime_ms": ms since the device powered up, "state": "running" (measuring), "stopped" or "idle"}."""
        s = P.parse_status_head(self._request(P.T_STATUS))
        state = {P.ACQ_STOPPED: "stopped", P.ACQ_RUNNING: "running", P.ACQ_IDLE: "idle"}.get(s["acq"], str(s["acq"]))
        return {"uptime_ms": s["uptime_ms"], "state": state}

    def accuracy(self) -> dict:
        """Each fingertip's accuracy, measured when it was calibrated at the factory and kept on the device:
        {finger name: Accuracy}, thumb to pinky. A finger maps to None when the device holds no figures for it (it
        isn't calibrated, or it was calibrated before the device kept its figures); every finger does with a firmware
        older than the figures. Read from the device once per connection (the calibration doesn't change while
        connected); streaming carries on meanwhile.

            for name, acc in hand.accuracy().items():
                if acc:
                    print(name, acc.position_um, "um rms", acc.angle_deg, "deg rms", acc.calibrated_at)
        """
        if self._accuracy is None:
            got = {}
            for slot, name in enumerate(self._wire):
                try:
                    data = self._request(P.T_ACCURACY, bytes([slot]))
                except HandError as e:
                    if getattr(e, "status", None) != P.STATUS_UNKNOWN:
                        raise
                    got = {}                    # an older firmware: no figures for any finger
                    break
                a = P.parse_accuracy(data)
                got[name] = None if a is None else Accuracy(finger=name, **a)
            self._accuracy = {n: got.get(n) for n in FINGER_NAMES}
        return dict(self._accuracy)

    def _meta_accuracy(self) -> Optional[dict]:
        """accuracy() for a file's description: {finger: figures dict or None}, or None when the device has no
        figures at all or doesn't answer (a recording never fails for want of them)."""
        try:
            acc = self.accuracy()
        except HandError:
            return None
        if not any(acc.values()):
            return None
        return {n: (None if a is None else {k: v for k, v in a.to_dict().items() if k != "finger"})
                for n, a in acc.items()}

    # ---- frames ---------------------------------------------------------------------------------
    def latest(self, timeout: float = 1.0) -> Frame:
        """The newest frame; waits up to timeout for the first one."""
        with self._latest_cv:
            if self._latest is None:
                self._latest_cv.wait_for(lambda: self._latest is not None or self._stop.is_set(), timeout)
            if self._latest is None:
                self._raise_if_failed()
                self._raise_if_newer(timeout)
                raise HandError("no frame from the device (is it streaming? call start())")
            return self._latest

    def frames(self, seconds: Optional[float] = None, count: Optional[int] = None,
               timeout: float = 2.0, config: Optional[SubscriptionConfig] = None) -> Iterator[Frame]:
        """Every frame as it arrives (blocking iterator), for seconds / count frames or until the loop breaks.
        Raises HandError if no frame comes for timeout seconds. config: a SubscriptionConfig to buffer fewer frames or
        cap this loop's rate (default: keep the newest 500, every frame). A slow consumer loses the oldest frames."""
        sub = _Sub(config or SubscriptionConfig.fifo(500))
        with self._lock:
            self._subs.append(sub)
        try:
            t_end = None if seconds is None else time.monotonic() + seconds
            n = 0
            while (count is None or n < count) and (t_end is None or time.monotonic() < t_end):
                wait = timeout if t_end is None else max(0.0, min(timeout, t_end - time.monotonic()))
                try:
                    f = sub.q.get(timeout=wait)
                except queue.Empty:
                    if t_end is not None and time.monotonic() >= t_end:
                        break
                    self._raise_if_failed()
                    self._raise_if_newer(timeout)
                    raise HandError(f"no frame from the device for {timeout:g} s") from None
                n += 1
                yield f
        finally:
            with self._lock:
                if sub in self._subs:
                    self._subs.remove(sub)

    def on_frame(self, callback: Callable[[Frame], None],
                 config: Optional[SubscriptionConfig] = None) -> Callable[[], None]:
        """Call callback(frame) for every frame, on the reader thread (keep it quick). config: a SubscriptionConfig to
        cap the callback's rate (max_rate_hz; capacity doesn't apply to a callback). Returns a function that removes it."""
        cb = _Cb(callback, config)
        with self._lock:
            self._callbacks.append(cb)

        def remove() -> None:
            with self._lock:
                if cb in self._callbacks:
                    self._callbacks.remove(cb)
        return remove

    # ---- files ----------------------------------------------------------------------------------
    def record(self, path, seconds: Optional[float] = None, count: Optional[int] = None, format: Optional[str] = None,
               *, every: int = 1, keep_invalid: bool = False, zeroed: Optional[bool] = None,
               timeout: float = 2.0, min_free_mb: Optional[float] = None) -> dict:
        """Record frames to a file and return when done (blocking): for seconds / count frames, or with neither until
        Ctrl+C; it also stops when less than min_free_mb (default 200 MB) is left on the file's disk. Ctrl+C keeps the
        file. To record in the background and stop when you choose: start_recording().
        format: "csv", "tsv" or "jsonl" (default: by the suffix; .txt is tab-separated). every: keep every Nth frame.
        keep_invalid: keep the warm-up frames. zeroed: the re-zero columns too (default: when re-zeroed). Writes
        `<file>.meta.json` beside it, the file's description (its details' stop_reason: "seconds", "count",
        "stopped" for Ctrl+C, "disk full"), and returns it."""
        from . import export as X
        from .files import MIN_FREE_MB, _DiskWatch, _source, _start_unix, device_details, frame_dict
        disk = _DiskWatch(path, MIN_FREE_MB if min_free_mb is None else min_free_mb)
        disk.refuse()
        w = X.Writer(path, format, zeroed=self._zero is not None if zeroed is None else zeroed, every=every,
                     keep_invalid=keep_invalid, device=device_details(self.info, self._meta_accuracy()),
                     source=_source())
        reason = "stopped"
        try:
            for f in self.frames(seconds=seconds, count=count, timeout=timeout):
                if disk.low():
                    reason = "disk full"
                    break
                if w.start_unix is None:
                    w.start_unix = _start_unix(f)
                w.write(frame_dict(f))
            else:
                reason = "count" if count is not None and w.frames >= count else "seconds"
        except KeyboardInterrupt:
            reason = "stopped"
            raise
        except BaseException:
            reason = "error"
            raise
        finally:
            w.details["stop_reason"] = reason
            meta = w.close()
        return meta

    def start_recording(self, path, format: Optional[str] = None, *, seconds: Optional[float] = None,
                        count: Optional[int] = None, every: int = 1, keep_invalid: bool = False,
                        zeroed: Optional[bool] = None, min_free_mb: Optional[float] = None, on_stop=None,
                        epoch: Optional[float] = None):
        """Start recording to a file in the background and return at once; it records until stop_recording() (or
        the returned recorder's stop()), or by itself after seconds / count frames when given, or when less than
        min_free_mb (default 200 MB) is left on the file's disk. Returns the Recorder (.frames, .running,
        .stop_reason, .wait()); on_stop(recorder) is called when it stops. One recording at a time per hand
        (RecordingError otherwise, or when the disk is already that full). For several hands at once:
        tarsio.start_recording([left, right], path).

            rec = hand.start_recording("session.csv")
            ...                                        # your own program; rec.frames counts what's written
            meta = hand.stop_recording()               # the file's description
        """
        from .files import MIN_FREE_MB, Recorder
        cur = self._recording
        if cur is not None and cur.running:
            raise RecordingError(f"this hand is already recording to {cur.path}: stop_recording() first")
        rec = Recorder(self, path, format, zeroed=zeroed, every=every, keep_invalid=keep_invalid, seconds=seconds,
                       count=count, min_free_mb=MIN_FREE_MB if min_free_mb is None else min_free_mb, on_stop=on_stop,
                       epoch=epoch)
        self._recording = rec
        return rec

    def stop_recording(self) -> Optional[dict]:
        """Stop the recording start_recording() started (if it hasn't stopped by itself); returns its file's
        description, None when there was none."""
        rec, self._recording = self._recording, None
        if rec is None:
            return None
        return rec.stop()

    @property
    def recording(self):
        """The recording start_recording() started while it still records, else None."""
        rec = self._recording
        return rec if rec is not None and rec.running else None

    def recorder(self, path, format: Optional[str] = None, **kw):
        """start_recording() for a with block, which stops it at its end:

            with hand.recorder("session.csv") as rec:
                ...                                    # your own loop; rec.frames counts what's written
        """
        return self.start_recording(path, format, **kw)

    # ---- re-zero --------------------------------------------------------------------------------
    def rezero(self, hold_s: float = 1.5, timeout_s: float = 10.0, still_mm: float = 5.0,
               still_deg: float = 4.0, min_fingers: int = 3) -> Zero:
        """Re-zero the hand: hold it flat and still while this runs. Each finger's pose and the hand orientation over
        the hold become the zero; from then on every frame also carries each finger's position_zeroed /
        quaternion_zeroed and the hand's orientation_zeroed relative to it. Retries the hold until timeout_s; raises
        RezeroError with the reason if no hold was still enough."""
        t_end = time.monotonic() + timeout_s
        why = "no frames"
        while time.monotonic() < t_end:
            hold = list(self.frames(seconds=hold_s, timeout=max(2.0, hold_s)))
            zero, why = _zero_from(hold, still_mm, still_deg, min_fingers)
            if zero is not None:
                self._zero = zero
                return zero
        raise RezeroError(f"re-zero failed: {why}")

    @property
    def zero(self) -> Optional[Zero]:
        """The current zero (a Zero), or None before rezero() / load_zero()."""
        return self._zero

    def clear_zero(self) -> None:
        """Forget the zero: frames carry no _zeroed fields until the next rezero()."""
        self._zero = None

    def save_zero(self, path) -> None:
        """Write the current zero to a JSON file (load_zero() restores it, e.g. in the next session)."""
        if self._zero is None:
            raise HandError("no zero to save: call rezero() first")
        z = self._zero
        Path(path).write_text(json.dumps({"serial": self.info.serial, "taken_at": z.taken_at, "orientation": z.orientation,
                                          "fingers": {k: [list(p), list(q)] for k, (p, q) in z.fingers.items()}},
                                         indent=1))

    def load_zero(self, path) -> Zero:
        """Use a zero save_zero() wrote (e.g. in an earlier session) instead of re-zeroing now; returns it."""
        d = json.loads(Path(path).read_text())
        self._zero = Zero(fingers={k: (tuple(p), tuple(q)) for k, (p, q) in d["fingers"].items()},
                          orientation=tuple(d["orientation"]) if d.get("orientation") else None,
                          taken_at=float(d["taken_at"]))
        return self._zero

    # ---- lifetime -------------------------------------------------------------------------------
    def close(self) -> None:
        """Finish a recording still running (stop_recording), stop the stream (best effort) and release the port."""
        if self._stop.is_set():
            return
        if self._recording is not None:
            try:
                self.stop_recording()
            except Exception:  # noqa: BLE001 (closing anyway)
                pass
        if self.streaming and self._error is None:
            try:
                self.stop()
            except Exception:  # noqa: BLE001 (closing anyway)
                pass
        self._stop.set()
        with self._latest_cv:
            self._latest_cv.notify_all()
        self._io.join(timeout=1.0)
        try:
            self._t.close()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self) -> "Hand":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __repr__(self) -> str:
        i = getattr(self, "info", None)
        return f"<Hand {i.port} {i.hand} serial={i.serial}>" if i else "<Hand (not connected)>"

    # ---- internals ------------------------------------------------------------------------------
    def _raise_if_failed(self) -> None:
        if self._error is not None:
            raise HandError(f"the link failed: {self._error}") from self._error
        if self._stop.is_set():
            raise HandError("the device is closed")

    def _raise_if_newer(self, window: float) -> None:
        # no frame this SDK can read came for `window` s, but frames it can't read did: a newer device
        t = self._unknown_at
        if t is not None and time.monotonic() - t <= max(window, 1.0):
            raise _NewerDevice(_NEWER)

    def _request(self, ftype: int, payload: bytes = b"", timeout: float = 1.0) -> bytes:
        self._raise_if_failed()
        what = _COMMANDS.get(ftype, "a command")
        with self._lock:
            self._seq = (self._seq + 1) & 0xFFFF
            seq = self._seq
            slot = [threading.Event(), None, b""]
            self._pending[seq] = slot
        try:
            with self._wlock:
                self._t.write(P.encode(ftype, seq, payload))
            if not slot[0].wait(timeout):
                self._raise_if_failed()
                raise HandError(f"no answer from the device ({what})")
        finally:
            with self._lock:
                self._pending.pop(seq, None)
        status, data = slot[1], slot[2]
        if status is None:            # woken without an answer: the link failed (or closed) while waiting
            self._raise_if_failed()
            raise HandError(f"the link closed before the device answered ({what})")
        if status != P.STATUS_OK:
            err = HandError(f"the device refused {what} (error {status})")
            err.status = status
            raise err
        return data

    def _keepalive(self) -> None:
        # the device stops a stream when the host goes quiet; a ping keeps it going
        while not self._stop.wait(P.KEEPALIVE_S):
            try:
                self._request(P.T_PING, b"ka", timeout=1.0)
            except HandError:
                if self._error is not None or self._stop.is_set():
                    return

    def _read_some(self) -> bytes:
        # pyserial's read(n) waits for all n bytes or its timeout (50 ms): asking for 4096 would hand frames over in
        # 50 ms bursts. Ask for what has arrived (at least 1 byte, waiting up to the timeout for it) instead.
        try:
            n = self._t.in_waiting
        except AttributeError:          # a transport that isn't a serial port: its read() returns what it has
            return self._t.read(4096)
        return self._t.read(max(1, n))

    def _read_loop(self) -> None:
        newer = 0
        try:
            while not self._stop.is_set():
                data = self._read_some()
                if not data:
                    continue
                for ftype, seq, payload in self._dec.feed(data):
                    if ftype & P.RESPONSE:
                        with self._lock:
                            slot = self._pending.get(seq)
                        if slot is not None and payload:
                            slot[1], slot[2] = payload[0], payload[1:]
                            slot[0].set()
                    elif ftype == P.T_HAND_FRAME:
                        self._on_hand(payload)
                    else:
                        self._unknown_at = time.monotonic()
                if self._dec.newer != newer:        # frames in a newer link format came in this read
                    newer, self._unknown_at = self._dec.newer, time.monotonic()
                self.stats["crc_errors"] = self._dec.crc_errors
        except Exception as e:  # noqa: BLE001 (unplugged, port error)
            if not self._stop.is_set():
                self._error = e
        finally:
            with self._lock:
                for slot in self._pending.values():
                    slot[0].set()
            with self._latest_cv:
                self._latest_cv.notify_all()

    def _on_hand(self, payload: bytes) -> None:
        if len(payload) != P.HAND_FRAME_SIZE:   # a hand frame format this SDK doesn't know
            self._unknown_at = time.monotonic()
            return
        try:
            frame = self._build_frame(payload)
        except (ValueError, struct.error):
            return
        self.stats["frames"] += 1
        with self._latest_cv:
            self._latest = frame
            self._latest_cv.notify_all()
        with self._lock:
            subs, cbs = list(self._subs), list(self._callbacks)
        t = frame.host_time
        for s in subs:
            if not s.wants(t):
                continue
            if s.q.full():
                try:
                    s.q.get_nowait()
                except queue.Empty:
                    pass
            s.q.put_nowait(frame)
        for c in cbs:
            if not c.wants(t):
                continue
            try:
                c.fn(frame)
            except Exception:  # noqa: BLE001 (a user callback must not stop the reader)
                self.stats["callback_errors"] += 1

    def _build_frame(self, payload: bytes) -> Frame:
        hdr, fingers_raw, att = P.parse_hand(payload)
        counter, t_us, frame_flags, button = hdr
        dropped = 0
        if self._last_counter is not None and counter > self._last_counter + 1:
            dropped = counter - self._last_counter - 1
            if self.rate_hz is None or self.rate_hz >= P.FULL_RATE_HZ:
                self.stats["dropped"] += dropped
            else:
                dropped = 0        # decimated on purpose
        self._last_counter = counter
        valid = bool(frame_flags & P.FRAME_VALID)
        zero = self._zero

        aq = att[0:4]
        orient = aq if att[4] & P.HAND_ATT_VALID else None
        hand = HandOrientation(orientation=orient, still=bool(att[4] & P.HAND_ATT_STILL), sample_us=att[5],
                    orientation_zeroed=(qmul(qconj(zero.orientation), orient)
                                        if zero and zero.orientation and orient else None))

        by_name = {}
        for i, name in enumerate(self._wire):
            v = fingers_raw[i]
            track = v[0]
            p, q = tuple(v[1:4]), tuple(v[4:8])
            tracked = bool(track & P.HAND_F_VALID)
            pz = qz = None
            if zero is not None and name in zero.fingers and tracked:
                p0, q0 = zero.fingers[name]
                pz, qz = vsub(p, p0), qmul(qconj(q0), q)
            by_name[name] = Finger(name=name, number=FINGER_NUMBERS[name], position=p, quaternion=q, tracked=tracked,
                                   fused=bool(track & P.HAND_F_FUSED), calibrated=bool(track & P.HAND_F_CALIBRATED),
                                   signal=bool(track & P.HAND_F_SIGNAL), metal=bool(track & P.HAND_F_METAL),
                                   held=bool(track & P.HAND_F_HELD), no_imu=bool(track & P.HAND_F_NO_IMU),
                                   position_zeroed=pz, quaternion_zeroed=qz, track=track)
        fingers = collections.OrderedDict((n, by_name[n]) for n in FINGER_NAMES)
        return Frame(counter=counter, device_time_us=t_us, host_time=time.monotonic(), valid=valid, fingers=fingers,
                     hand=hand, button_held=bool(button & P.BUTTON_HELD),
                     button_presses=(button & P.BUTTON_PRESSES) >> 4, dropped_before=dropped)


def _zero_from(hold: list, still_mm: float, still_deg: float, min_fingers: int):
    """(Zero, "") from a hold's frames, or (None, why)."""
    if not hold:
        return None, "no frames during the hold"
    fingers, spread_mm, spread_deg, moved = {}, {}, {}, []
    for name in FINGER_NAMES:
        s = [f[name] for f in hold if f[name].tracked]
        if len(s) < max(5, len(hold) // 2):
            continue
        p = vmean(x.position for x in s)
        q = qmean(x.quaternion for x in s)
        dmm = max(vnorm(vsub(x.position, p)) for x in s) * 1e3
        ddeg = max(qangle_deg(x.quaternion, q) for x in s)
        spread_mm[name], spread_deg[name] = round(dmm, 2), round(ddeg, 2)
        if dmm > still_mm or ddeg > still_deg:
            moved.append(f"{name} moved {dmm:.1f} mm / {ddeg:.1f} deg")
        fingers[name] = (p, q)
    if len(fingers) < min_fingers:
        return None, (f"only {len(fingers)} finger(s) tracked during the hold ({min_fingers} needed): are the fingers "
                      "plugged in and the device calibrated?")
    if moved:
        return None, "hold the hand still: " + ", ".join(moved)
    oq = [f.hand.orientation for f in hold if f.hand.orientation is not None]
    return Zero(fingers=fingers, orientation=qmean(oq) if oq else None, taken_at=time.time(),
                spread_mm=spread_mm, spread_deg=spread_deg), ""
