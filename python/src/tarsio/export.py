"""Tarsio frame files: frames saved as CSV, TSV or JSON Lines for any program to read, with a description beside them.

    import tarsio

    with tarsio.connect() as hand:
        hand.record("session.csv", seconds=10)        # .csv, .tsv, .txt (tab-separated) or .jsonl
    frames = tarsio.read("session.csv")

A file holds one frame per row (CSV, TSV) or per line (JSON Lines). `session.csv.meta.json` beside it says what it
holds: the device, when the session started, how many frames, the conventions, and every column with its unit and
meaning. Spreadsheets, pandas, MATLAB, R and Excel read the CSV and TSV files as they are.

  * CSV and TSV: a header row of column names (columns()), then one frame per row. Flags are 0 or 1. A value the frame
    doesn't have is an empty cell: an untracked finger's position and orientation, the hand's orientation before the
    device has it.
  * JSON Lines: one JSON object per line, nested the way Frame.to_dict() is (normalize()), with null for an empty value.
  * Frames from the device's warm-up (valid = 0) are left out unless asked for; every=N keeps every Nth frame.

This module uses only the Python standard library and nothing else from its package. Tarsio Studio writes its exports
in this same format, so a file from either one reads the same way.
"""
from __future__ import annotations

import csv
import json
import math
import os
import time
from collections import namedtuple
from pathlib import Path

SCHEMA = "tarsio-frames"
SCHEMA_VERSION = 1
FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")
FINGER_NUMBERS = {n: i + 1 for i, n in enumerate(FINGER_NAMES)}     # 1 thumb ... 5 pinky, the same on both hands
FLAGS = ("calibrated", "signal", "fused", "metal", "held", "no_imu")
# Joint angles and joint positions: only in files from Tarsio Studio (the SDK doesn't compute them). POINTS: the
# joints whose positions are given, base to tip, and the fingertip.
JOINTS = {"thumb": ("abd", "cmc", "mcp", "ip"), "index": ("abd", "mcp", "pip", "dip"),
          "middle": ("abd", "mcp", "pip", "dip"), "ring": ("abd", "mcp", "pip", "dip"),
          "pinky": ("abd", "mcp", "pip", "dip")}
POINTS = {"thumb": ("cmc", "mcp", "ip", "tip"), "index": ("mcp", "pip", "dip", "tip"),
          "middle": ("mcp", "pip", "dip", "tip"), "ring": ("mcp", "pip", "dip", "tip"),
          "pinky": ("mcp", "pip", "dip", "tip")}
FORMATS = {"csv": "comma-separated values", "tsv": "tab-separated values", "jsonl": "JSON Lines"}
SUFFIXES = {".csv": "csv", ".tsv": "tsv", ".tab": "tsv", ".txt": "tsv", ".jsonl": "jsonl", ".ndjson": "jsonl"}
_ALIASES = {"txt": "tsv", "tab": "tsv", "ndjson": "jsonl"}
META_SUFFIX = ".meta.json"
FRAME_PERIOD_S = 0.0042                 # the device's frame period (about 238 frames a second)
WRAP_US = 1 << 32                       # the device's microsecond clock wraps here (about 71.6 minutes)
# decimals kept: positions 1 um, quaternions 1e-6, times 1 us
P_DIGITS, Q_DIGITS, T_DIGITS, J_DIGITS = 6, 6, 6, 3

CONVENTIONS = [
    "Positions are in meters and rotations are unit quaternions (w, x, y, z).",
    "The hand frame is fixed to the back of the hand: finger positions and orientations are in it, so they change "
    "when a finger bends or spreads, not when the whole hand moves.",
    "Hand frame axes: +x across the hand (toward the thumb on a right hand, the little finger on a left hand), +y "
    "toward the wrist (the fingers point along -y), +z out of the back of the hand.",
    "Fingertip frame axes (the sensor on each nail): +x along the finger toward the knuckle, +y across the nail, +z "
    "out of the nail.",
    "A finger's quaternion turns its fingertip frame into the hand frame (v_hand = R(q) v_fingertip).",
    "The hand's quaternion turns the hand frame into a level world frame: z up, x and y level, starting where the "
    "hand frame's x and y pointed when the device started measuring.",
    "Use a finger's position and orientation only where its tracked column is 1: they are empty otherwise.",
    "The _zeroed columns (when present) are relative to the last re-zero: position minus the re-zero position (hand "
    "frame), and the rotation since the re-zero.",
    "Joint angles (when present) are in degrees: 0 with the hand flat and the fingers "
    "together, bending toward the palm positive.",
    "Joint positions (when present) are the joint centers and fingertip estimated by Tarsio Studio, in meters in "
    "the hand frame "
    "(the same frame as the fingertip positions, which are where each fingertip's sensor sits).",
]

_FLAG_TEXT = {
    "calibrated": "the {n} sensor has its factory calibration",
    "signal": "the {n} sensor receives a strong signal",
    "fused": "the {n} pose blends the device's measurement with the fingertip's motion sensor",
    "metal": "metal near the {n}: its position is held at the last clean frame's",
    "held": "the {n} is still relative to the hand: its pose is held steady",
    "no_imu": "the {n} motion sensor isn't answering (the pose comes from the device's measurement alone)",
}
_JOINT_TEXT = {
    "abd": "side-to-side angle at the {n}'s knuckle",
    "mcp": "bend at the {n}'s knuckle (MCP joint)",
    "pip": "bend at the {n}'s middle joint (PIP joint)",
    "dip": "bend at the {n}'s end joint (DIP joint)",
    "cmc": "bend at the thumb's base (CMC joint)",
    "ip": "bend at the thumb's end joint (IP joint)",
}
_THUMB_TEXT = {"abd": "side-to-side angle at the thumb's base (CMC joint)", "mcp": "bend at the thumb's MCP joint"}
_POINT_TEXT = {"mcp": "knuckle (MCP joint)", "pip": "middle joint (PIP joint)", "dip": "end joint (DIP joint)",
               "tip": "fingertip (the end of the last bone)", "cmc": "base (CMC joint)", "ip": "IP joint"}
_THUMB_POINT_TEXT = {"mcp": "MCP joint", "tip": "tip (the end of the last bone)"}

Column = namedtuple("Column", "name unit description path kind")


def _spec(zeroed: bool = False, joints: bool = False, joint_positions: bool = False) -> list:
    """Every column in order, with where its value sits in a frame's nested form (path) and its type (kind)."""
    cols = []

    def add(name, unit, text, path, kind="float"):
        cols.append(Column(name, unit, text, path, kind))

    add("time_s", "s", "time since the recording started (the device's clock; the computer's clock in files "
        "recorded together with another hand)", ("time_s",))
    add("unix_time", "s", "the frame's time as Unix time (seconds since 1970-01-01 UTC): the session's start by the "
        "computer's clock, plus time_s", ("unix_time",))
    add("counter", "", "the device's frame number (it restarts when the device starts measuring again)",
        ("counter",), "int")
    add("device_time_us", "us", "the device's microsecond clock at the frame (it wraps every 2^32 us, about "
        "71.6 minutes)", ("device_time_us",), "int")
    add("valid", "0/1", "1 for a frame of a running measurement; 0 for the ~150 ms warm-up after the device starts",
        ("valid",), "bool")
    add("dropped_before", "frames", "frames lost on the USB link just before this one", ("dropped_before",), "int")
    add("button_held", "0/1", "the device's button is held down", ("button_held",), "bool")
    add("button_presses", "", "the button's press counter (it counts 0 to 7 and wraps)", ("button_presses",), "int")
    for k, c in enumerate("wxyz"):
        add(f"hand_q{c}", "", f"the hand's orientation (hand frame to level world frame), quaternion {c}; empty until "
            "the device has it", ("hand", "orientation", k))
    add("hand_still", "0/1", "the device reads the whole hand as holding still", ("hand", "still"), "bool")
    if zeroed:
        for k, c in enumerate("wxyz"):
            add(f"hand_zeroed_q{c}", "", f"the hand's rotation since the re-zero, quaternion {c}",
                ("hand", "orientation_zeroed", k))
    for n in FINGER_NAMES:
        f = ("fingers", n)
        add(f"{n}_tracked", "0/1", f"the {n} has a pose this frame (its position and orientation are empty when 0)",
            f + ("tracked",), "bool")
        for k, c in enumerate("xyz"):
            add(f"{n}_{c}_m", "m", f"the {n} fingertip's position in the hand frame, {c}", f + ("position", k))
        for k, c in enumerate("wxyz"):
            add(f"{n}_q{c}", "", f"the {n} fingertip's orientation (fingertip frame to hand frame), quaternion {c}",
                f + ("quaternion", k))
        for flag in FLAGS:
            add(f"{n}_{flag}", "0/1", _FLAG_TEXT[flag].format(n=n), f + (flag,), "bool")
        if zeroed:
            for k, c in enumerate("xyz"):
                add(f"{n}_zeroed_{c}_m", "m", f"the {n} fingertip's position minus its re-zero position, {c}",
                    f + ("position_zeroed", k))
            for k, c in enumerate("wxyz"):
                add(f"{n}_zeroed_q{c}", "", f"the {n} fingertip's rotation since the re-zero, quaternion {c}",
                    f + ("quaternion_zeroed", k))
        if joints:
            for j in JOINTS[n]:
                text = _THUMB_TEXT.get(j) if n == "thumb" else None
                add(f"{n}_{j}_deg", "deg", (text or _JOINT_TEXT[j].format(n=n)) + ", estimated by Tarsio Studio",
                    f + ("joints_deg", j))
        if joint_positions:
            for pt in POINTS[n]:
                what = (_THUMB_POINT_TEXT.get(pt) if n == "thumb" else None) or _POINT_TEXT[pt]
                for k, c in enumerate("xyz"):
                    add(f"{n}_{pt}_{c}_m", "m",
                        f"the {n}'s {what} position in the hand frame, estimated by Tarsio Studio, {c}",
                        f + ("joint_positions", pt, k))
    return cols


def columns(zeroed: bool = False, joints: bool = False, joint_positions: bool = False) -> list:
    """The columns of a CSV or TSV file, in order: [{"name", "unit", "description"}]. zeroed: with the re-zero
    columns; joints, joint_positions: with Tarsio Studio's joint angles, joint positions."""
    return [{"name": c.name, "unit": c.unit, "description": c.description}
            for c in _spec(zeroed, joints, joint_positions)]


def format_of(path, format: str | None = None) -> str:
    """"csv", "tsv" or "jsonl": format when given (also "txt", "tab", "ndjson"), else by the file's suffix."""
    if format:
        f = str(format).lower().lstrip(".")
        f = _ALIASES.get(f, f)
        if f not in FORMATS:
            raise ValueError(f"unknown format {format!r}: use csv, tsv or jsonl")
        return f
    suffix = Path(path).suffix.lower()
    if suffix not in SUFFIXES:
        raise ValueError(f"can't tell the format of {Path(path).name!r}: name it .csv, .tsv, .txt (tab-separated) or "
                         ".jsonl, or pass format=")
    return SUFFIXES[suffix]


def meta_path(path) -> Path:
    """The description beside a frame file: session.csv -> session.csv.meta.json."""
    return Path(str(path) + META_SUFFIX)


# ---- values -------------------------------------------------------------------------------------------------------
def _num(v, digits):
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return round(v, digits) + 0.0                  # (+ 0.0: no "-0.0")


def _vec(v, n, digits):
    if v is None:
        return None
    try:
        out = [_num(x, digits) for x in v]
    except TypeError:
        return None
    return out if len(out) == n and None not in out else None


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def normalize(frame: dict, *, zeroed: bool = False, joints: bool = False, joint_positions: bool = False) -> dict:
    """A frame (a dict nested like Frame.to_dict(); missing keys read as empty or off) as a file holds it: rounded
    (positions to 1 um, quaternions to 1e-6, times to 1 us, angles to 0.001 deg), an untracked finger's pose empty
    (None), the re-zero fields only with zeroed, the joint angles only with joints, the joint positions only with
    joint_positions. What JSON Lines files hold and what read() gives back."""
    g = frame.get
    h = g("hand") or {}
    orientation = _vec(h.get("orientation"), 4, Q_DIGITS)
    hand = {"orientation": orientation, "still": bool(h.get("still", False))}
    if zeroed:
        hand["orientation_zeroed"] = _vec(h.get("orientation_zeroed"), 4, Q_DIGITS) if orientation else None
    fingers = {}
    given = g("fingers") or {}
    for n in FINGER_NAMES:
        f = given.get(n) or {}
        tracked = bool(f.get("tracked", False))
        d = {"tracked": tracked,
             "position": _vec(f.get("position"), 3, P_DIGITS) if tracked else None,
             "quaternion": _vec(f.get("quaternion"), 4, Q_DIGITS) if tracked else None}
        for flag in FLAGS:
            d[flag] = bool(f.get(flag, False))
        if zeroed:
            d["position_zeroed"] = _vec(f.get("position_zeroed"), 3, P_DIGITS) if tracked else None
            d["quaternion_zeroed"] = _vec(f.get("quaternion_zeroed"), 4, Q_DIGITS) if tracked else None
        if joints:
            jd = f.get("joints_deg") or {}
            vals = {j: _num(jd.get(j), J_DIGITS) for j in JOINTS[n]}
            d["joints_deg"] = vals if any(v is not None for v in vals.values()) else None
        if joint_positions:
            jp = f.get("joint_positions") or {}
            pts = {pt: _vec(jp.get(pt), 3, P_DIGITS) for pt in POINTS[n]}
            d["joint_positions"] = pts if any(v is not None for v in pts.values()) else None
        fingers[n] = d
    return {"time_s": _num(g("time_s"), T_DIGITS), "unix_time": _num(g("unix_time"), T_DIGITS),
            "counter": _int(g("counter")), "device_time_us": _int(g("device_time_us")),
            "valid": bool(g("valid", True)), "dropped_before": _int(g("dropped_before")),
            "button_held": bool(g("button_held", False)), "button_presses": _int(g("button_presses")),
            "hand": hand, "fingers": fingers}


def _get(d, path):
    for k in path:
        if d is None:
            return None
        d = d[k] if isinstance(k, int) else d.get(k)
    return d


def _cell(v) -> str:
    if v is None:
        return ""
    if v is True:
        return "1"
    if v is False:
        return "0"
    return str(v)


def _parse(cell: str, kind: str):
    cell = cell.strip()
    if cell == "":
        return None
    if kind == "bool":
        return cell.lower() in ("1", "true", "yes")
    if kind == "int":
        return int(float(cell))
    return float(cell)


# ---- writing ------------------------------------------------------------------------------------------------------
class Writer:
    """Writes frames to a file, and its description beside it (meta_path):

        with Writer("session.csv", device={"serial": ..., "hand": "right"}) as w:
            for frame in frames:          # dicts nested like Frame.to_dict()
                w.write(frame)

    format: "csv", "tsv" or "jsonl" (default: by the suffix). zeroed: the re-zero columns too; joints,
    joint_positions: the joint angles, the joint positions too. every: keep every Nth frame. keep_invalid: keep the
    warm-up frames (valid False). start_unix: the session's start as Unix time (unix_time = start_unix + time_s; empty without it). A frame's time_s and unix_time
    are used as given when it has them; else time_s is its device clock (unwrapped) since the first frame written to
    this Writer. device: what to say about the device ({"serial", "hand", "firmware"}); source: what wrote the file;
    details: anything else for the description. meta=False: no description file."""

    def __init__(self, path, format: str | None = None, *, zeroed: bool = False, joints: bool = False,
                 joint_positions: bool = False, every: int = 1, keep_invalid: bool = False,
                 start_unix: float | None = None, device: dict | None = None, source: str = "", details: dict | None = None, meta: bool = True) -> None:
        self.path = Path(path)
        self.format = format_of(self.path, format)
        self.zeroed, self.joints, self.joint_positions = bool(zeroed), bool(joints), bool(joint_positions)
        self.every = max(1, int(every))
        self.keep_invalid = bool(keep_invalid)
        self.start_unix = None if start_unix is None else float(start_unix)
        self.device = dict(device or {})
        self.source = str(source)
        self.details = dict(details or {})
        self.frames = 0                     # frames written
        self.invalid = 0                    # warm-up frames left out
        self.meta = None
        self._spec = _spec(self.zeroed, self.joints, self.joint_positions)
        self._paths = [c.path for c in self._spec]
        self._created = time.time()
        self._seen = 0
        self._dropped = 0
        self._first_us = self._last_us = None
        self._wraps = 0
        self._t_first = self._t_last = None
        self._meta_on = bool(meta)
        self._fh = open(self.path, "w", encoding="utf-8", newline="")
        self._csv = None
        if self.format != "jsonl":
            self._csv = csv.writer(self._fh, delimiter="," if self.format == "csv" else "\t", lineterminator="\n")
            self._csv.writerow([c.name for c in self._spec])
        if self._meta_on:
            self._write_meta(complete=False)

    def _time(self, us: int) -> float:
        if self._last_us is not None and us < self._last_us - (1 << 31):
            self._wraps += 1
        self._last_us = us
        full = us + self._wraps * WRAP_US
        if self._first_us is None:
            self._first_us = full
        return (full - self._first_us) / 1e6

    def write(self, frame: dict) -> bool:
        """Add a frame (a dict nested like Frame.to_dict()); False when it was left out (warm-up, or every=N)."""
        if self._fh is None:
            raise ValueError("the file is closed")
        t = frame.get("time_s")
        us = frame.get("device_time_us")
        if t is None and us is not None:
            t = self._time(int(us))
        dropped = self._dropped + _int(frame.get("dropped_before"))
        if not self.keep_invalid and not frame.get("valid", True):
            self.invalid += 1
            self._dropped = dropped
            return False
        k, self._seen = self._seen, self._seen + 1
        if k % self.every:
            self._dropped = dropped           # (counted on the next frame written)
            return False
        self._dropped = 0
        unix = frame.get("unix_time")
        if unix is None and t is not None and self.start_unix is not None:
            unix = self.start_unix + float(t)
        nf = normalize(dict(frame, time_s=t, unix_time=unix, dropped_before=dropped), zeroed=self.zeroed,
                       joints=self.joints, joint_positions=self.joint_positions)
        if self._csv is not None:
            self._csv.writerow([_cell(_get(nf, p)) for p in self._paths])
        else:
            self._fh.write(json.dumps(nf, separators=(",", ":")) + "\n")
        self.frames += 1
        if nf["time_s"] is not None:
            if self._t_first is None:
                self._t_first = nf["time_s"]
            self._t_last = nf["time_s"]
        return True

    def close(self) -> dict | None:
        """Finish the file and its description; returns the description (None with meta=False)."""
        if self._fh is not None:
            self._fh.close()
            self._fh = None
            if self._meta_on:
                self._write_meta(complete=True)
        return self.meta

    def discard(self) -> None:
        """Close and delete the file and its description (a canceled export)."""
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        for p in (self.path, meta_path(self.path)):
            try:
                p.unlink()
            except OSError:
                pass

    def __enter__(self) -> "Writer":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _write_meta(self, complete: bool) -> None:
        def when(t):
            return None if t is None else time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(t))
        dur = None if self._t_first is None else round(self._t_last - self._t_first, T_DIGITS)
        self.meta = {
            "schema": SCHEMA, "schema_version": SCHEMA_VERSION,
            "file": self.path.name, "format": self.format, "format_name": FORMATS[self.format],
            "source": self.source, "created": when(self._created), "created_unix": round(self._created, 3),
            "device": self.device,
            "start": when(self.start_unix), "start_unix": self.start_unix,
            "frames": self.frames, "duration_s": dur, "every": self.every,
            "frame_period_s": round(FRAME_PERIOD_S * self.every, 6),
            "warmup_frames": "kept" if self.keep_invalid else "left out", "warmup_frames_left_out": self.invalid,
            "complete": bool(complete),
            "conventions": CONVENTIONS,
            "columns": columns(self.zeroed, self.joints, self.joint_positions),
        }
        if self.details:
            self.meta["details"] = self.details
        mp = meta_path(self.path)
        tmp = Path(str(mp) + ".tmp")
        tmp.write_text(json.dumps(self.meta, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, mp)


def write(frames, path, format: str | None = None, **kw) -> dict | None:
    """Write frames (dicts nested like Frame.to_dict()) to path in one go; kw as Writer's. Returns the description."""
    with Writer(path, format, **kw) as w:
        for f in frames:
            w.write(f)
    return w.meta


# ---- reading ------------------------------------------------------------------------------------------------------
def read_meta(path) -> dict:
    """The description beside a frame file ({} without one)."""
    try:
        return json.loads(meta_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _sniff(path: Path, format: str | None) -> str:
    if format:
        return format_of(path, format)
    with open(path, encoding="utf-8-sig") as fh:
        head = fh.readline()
    if head.lstrip().startswith("{"):
        return "jsonl"
    return "tsv" if "\t" in head else "csv"


def _row_reader(header: list):
    """A function turning a CSV / TSV row into the frame's nested form (normalize()'s), by the header's columns
    (unknown ones are skipped)."""
    full = {c.name: c for c in _spec(True, True, True)}
    names = [h.strip() for h in header]
    present = [full[n].path for n in names if n in full]
    zeroed = any(k in ("orientation_zeroed", "position_zeroed", "quaternion_zeroed") for p in present for k in p)
    joints = any("joints_deg" in p for p in present)
    joint_positions = any("joint_positions" in p for p in present)
    sizes = {}
    for c in full.values():
        if isinstance(c.path[-1], int):
            sizes[c.path[:-1]] = sizes.get(c.path[:-1], 0) + 1
    scalars, groups = [], {}
    for i, n in enumerate(names):
        c = full.get(n)
        if c is None:
            continue
        if isinstance(c.path[-1], int) or (len(c.path) > 1 and c.path[-2] == "joints_deg"):
            groups.setdefault(c.path[:-1], []).append((i, c.path[-1], c.kind))
        else:
            scalars.append((i, c.path, c.kind))

    def put(d, path, v):
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = v

    def read_row(row: list) -> dict:
        nf = normalize({}, zeroed=zeroed, joints=joints, joint_positions=joint_positions)
        points = {}
        for i, path, kind in scalars:
            v = _parse(row[i] if i < len(row) else "", kind)
            if v is not None or kind == "float":
                put(nf, path, v)
        for gpath, items in groups.items():
            if gpath[-1] == "joints_deg":
                d = {j: None for j in JOINTS[gpath[1]]}
                for i, key, kind in items:
                    d[key] = _parse(row[i] if i < len(row) else "", kind)
                put(nf, gpath, d if any(v is not None for v in d.values()) else None)
            else:
                vec = [None] * sizes[gpath]
                for i, key, kind in items:
                    vec[key] = _parse(row[i] if i < len(row) else "", kind)
                vec = vec if None not in vec else None
                if gpath[-2] == "joint_positions":         # (a finger's points: put together below)
                    points.setdefault(gpath[:-1], {pt: None for pt in POINTS[gpath[1]]})[gpath[-1]] = vec
                else:
                    put(nf, gpath, vec)
        for gpath, pts in points.items():
            put(nf, gpath, pts if any(v is not None for v in pts.values()) else None)
        return nf
    return read_row


def iter_frames(path, format: str | None = None):
    """The frames of a frame file, one at a time, nested the way normalize() gives them. format: by the file's
    contents unless given (a header row with tabs reads as TSV, a first line starting with "{" as JSON Lines)."""
    path = Path(path)
    fmt = _sniff(path, format)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        if fmt == "jsonl":
            for line in fh:
                line = line.strip()
                if line:
                    yield json.loads(line)
            return
        rows = csv.reader(fh, delimiter="," if fmt == "csv" else "\t")
        header = next(rows, None)
        if header is None:
            return
        read_row = _row_reader(header)
        for row in rows:
            if row:
                yield read_row(row)


def read(path, format: str | None = None) -> tuple:
    """(description, frames): a frame file's description (read_meta) and all its frames (iter_frames)."""
    return read_meta(path), list(iter_frames(path, format))


def convert(src, dst, format: str | None = None, *, every: int = 1) -> dict | None:
    """Write a frame file again in another format (by dst's suffix, or format): the same frames and description.
    every: keep every Nth frame. Returns the new description."""
    meta = read_meta(src)
    frames = iter_frames(src)
    first = next(frames, None)
    zeroed = joints = joint_positions = False
    if first is not None:
        zeroed = "orientation_zeroed" in (first.get("hand") or {})
        joints = any("joints_deg" in (f or {}) for f in (first.get("fingers") or {}).values())
        joint_positions = any("joint_positions" in (f or {}) for f in (first.get("fingers") or {}).values())
    details = dict(meta.get("details") or {}, converted_from=Path(src).name)
    with Writer(dst, format, zeroed=zeroed, joints=joints, joint_positions=joint_positions, every=every,
                keep_invalid=True,
                start_unix=meta.get("start_unix"), device=meta.get("device"), source=meta.get("source", ""),
                details=details) as w:
        if first is not None:
            w.write(first)
            for f in frames:
                w.write(f)
    return w.meta
