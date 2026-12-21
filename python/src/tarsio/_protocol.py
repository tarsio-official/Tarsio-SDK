"""The device's USB wire format, as far as the SDK reads it.

Frame on the wire (little endian):  A5 5A | ver u8 | type u8 | len u16 | seq u16 | payload | crc32 u32
crc32 = zlib CRC-32 over ver..payload. A request gets one response of type | 0x80, same seq, whose
payload starts with a status byte (0 = OK). While streaming, the device sends hand frames: the fingertip poses and
the hand's orientation, both computed on the device.
"""
from __future__ import annotations

import math
import struct
import zlib

SYNC = b"\xA5\x5A"
VERSION = 1
HDR_LEN = 8
OVERHEAD = HDR_LEN + 4
RESPONSE = 0x80
MAX_PAYLOAD = 1024

# frame types
T_PING, T_INFO = 0x01, 0x02
T_STREAM, T_STATUS, T_MEASURE = 0x21, 0x22, 0x24
T_ACCURACY = 0x2F                # u8 finger slot 0-4 -> that fingertip's accuracy figures
T_HAND_FRAME = 0x44

STATUS_OK = 0
STATUS_UNKNOWN = 4             # the device doesn't know the command (an older firmware)

STREAM_OFF, STREAM_ON = 0, 5
MODE_READY = 1
ACQ_STOPPED, ACQ_RUNNING, ACQ_IDLE = 0, 1, 2

# INFO: the fields the SDK reads (magic, mode, protocol version, serial number, firmware version, build ID); the rest
# is ignored
INFO_FMT = "<IBB10x6s6x16xI16s"
INFO_SIZE = struct.calcsize(INFO_FMT)
INFO_MAGIC = 0x4F464E49
INFO_PROTO_SERIAL = 2
# STATUS: uptime and the measuring state (the rest is ignored)
STATUS_HEAD_FMT = "<I3xB"

# ACCURACY: a fingertip's accuracy figures, measured when it was calibrated and kept on the device. 32 B: flags,
# which pose the angle figure is for, the calibration's Unix time, position (um rms), repeatability (um), angle
# (deg rms); a figure the calibration didn't give is NaN
ACCURACY_FMT = "<BB2xIfff12x"
ACCURACY_SIZE = struct.calcsize(ACCURACY_FMT)
ACC_VALID, ACC_ANGLE_FUSED = 0x01, 0x01

# the hand frame: a 12-byte header, 5 fingers, the hand orientation. 100 B.
HAND_HDR_FMT = "<IIBB2x"                         # counter, device time (us), frame flags, button
HAND_FINGER_FMT = "<B3h4h"                       # status bits, p[3] (1e-5 m), q[4] (w,x,y,z; 1/32767)
HAND_FRAME_ATT_FMT = "<4hBI"                     # q[4] (w,x,y,z; 1/32767) hand -> level world, status bits, time (us)
HAND_P_LSB_M = 1e-5
HAND_P_DIGITS = 5          # positions rounded to the LSB: 0.01917, not 0.019170000000000003
HAND_Q_LSB = 1.0 / 32767.0
N_FINGERS = 5
HAND_HDR_SIZE = struct.calcsize(HAND_HDR_FMT)
HAND_FINGER_SIZE = struct.calcsize(HAND_FINGER_FMT)
HAND_FRAME_ATT_SIZE = struct.calcsize(HAND_FRAME_ATT_FMT)
HAND_FRAME_SIZE = HAND_HDR_SIZE + N_FINGERS * HAND_FINGER_SIZE + HAND_FRAME_ATT_SIZE      # 100 B

# bits
FRAME_VALID = 0x01
HAND_F_CALIBRATED, HAND_F_VALID, HAND_F_FUSED, HAND_F_METAL = 0x01, 0x02, 0x04, 0x08
HAND_F_HELD, HAND_F_NO_IMU, HAND_F_SIGNAL = 0x10, 0x20, 0x40
HAND_ATT_VALID, HAND_ATT_STILL = 0x01, 0x02
BUTTON_HELD, BUTTON_PRESSES = 0x80, 0x70

# timing
KEEPALIVE_S = 3.0          # a streaming host sends something this often, or the device stops the stream
FULL_RATE_HZ = 238         # the device's full frame rate (238.1 frames/s)


def encode(ftype: int, seq: int, payload: bytes = b"") -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"payload {len(payload)} > {MAX_PAYLOAD}")
    body = struct.pack("<BBHH", VERSION, ftype, len(payload), seq & 0xFFFF) + payload
    return SYNC + body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)


class Decoder:
    """Splits a byte stream into (type, seq, payload) frames; on a bad header or CRC it skips to the next sync."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.crc_errors = 0
        self.newer = 0          # intact frames in a newer link format than this SDK reads (a newer device)

    def feed(self, data: bytes) -> list:
        self.buf += data
        out = []
        b = self.buf
        while True:
            i = b.find(0xA5)
            if i < 0:
                b.clear()
                break
            if i:
                del b[:i]
            if len(b) < 2:
                break
            if b[1] != 0x5A:
                del b[:1]
                continue
            if len(b) < HDR_LEN:
                break
            ver, ftype, n, seq = struct.unpack_from("<BBHH", b, 2)
            if ver > VERSION and n <= MAX_PAYLOAD:
                if len(b) < OVERHEAD + n:
                    break
                crc, = struct.unpack_from("<I", b, HDR_LEN + n)
                if zlib.crc32(bytes(b[2:HDR_LEN + n])) & 0xFFFFFFFF == crc:
                    self.newer += 1         # skipped whole: this SDK can't read it
                    del b[:OVERHEAD + n]
                    continue
            if ver != VERSION or n > MAX_PAYLOAD:
                del b[:1]
                continue
            if len(b) < OVERHEAD + n:
                break
            crc, = struct.unpack_from("<I", b, HDR_LEN + n)
            if zlib.crc32(bytes(b[2:HDR_LEN + n])) & 0xFFFFFFFF != crc:
                self.crc_errors += 1
                del b[:1]
                continue
            out.append((ftype, seq, bytes(b[HDR_LEN:HDR_LEN + n])))
            del b[:OVERHEAD + n]
        return out


def stream_request(mode: int, rate_hz: int) -> bytes:
    return struct.pack("<BHH", mode, rate_hz, 0)


def parse_info(data: bytes) -> dict:
    data = bytes(data)
    if len(data) < INFO_SIZE:
        raise ValueError("not an INFO payload")
    magic, mode, proto, sn, fw, build = struct.unpack_from(INFO_FMT, data)
    if magic != INFO_MAGIC:
        raise ValueError("not an INFO payload")
    serial = None                    # a firmware that doesn't send its serial number: None
    if proto >= INFO_PROTO_SERIAL:
        h = sn.hex().upper()
        serial = f"{h[0:4]}-{h[4:8]}-{h[8:12]}"
    return dict(mode=mode, proto=proto, serial=serial, fw_version=fw,
                build=build.rstrip(b"\0").decode(errors="replace"))


def parse_status_head(data: bytes) -> dict:
    up, acq = struct.unpack_from(STATUS_HEAD_FMT, data)
    return dict(uptime_ms=up, acq=acq)


def parse_accuracy(data: bytes):
    """ACCURACY payload -> {position_um, repeatability_um, angle_deg, angle_fused, calibrated_unix} (a figure the
    calibration didn't give: None), or None when the device holds no figures for the finger."""
    data = bytes(data)
    if len(data) < ACCURACY_SIZE:
        return None
    valid, flags, when, pos, rep, ang = struct.unpack_from(ACCURACY_FMT, data)
    if not valid & ACC_VALID:
        return None

    def fig(v):
        return float(v) if math.isfinite(v) else None
    return dict(position_um=fig(pos), repeatability_um=fig(rep), angle_deg=fig(ang),
                angle_fused=bool(flags & ACC_ANGLE_FUSED), calibrated_unix=int(when))


def _unit(qi) -> tuple:
    q = [v * HAND_Q_LSB for v in qi]
    n = math.sqrt(sum(v * v for v in q))
    return tuple(v / n for v in q) if n > 0 else tuple(q)


def parse_hand(data: bytes) -> tuple:
    """T_HAND_FRAME payload -> (header tuple, [5 finger tuples (status bits, px,py,pz in m, qw,qx,qy,qz)], att tuple
    (qw,qx,qy,qz, status, sample_us)), the quaternions renormalized."""
    if len(data) != HAND_FRAME_SIZE:
        raise ValueError(f"hand frame {len(data)} B != {HAND_FRAME_SIZE}")
    hdr = struct.unpack_from(HAND_HDR_FMT, data)
    off = HAND_HDR_SIZE
    fingers = []
    for i in range(N_FINGERS):
        v = struct.unpack_from(HAND_FINGER_FMT, data, off + i * HAND_FINGER_SIZE)
        fingers.append((v[0],) + tuple(round(x * HAND_P_LSB_M, HAND_P_DIGITS) for x in v[1:4]) + _unit(v[4:8]))
    a = struct.unpack_from(HAND_FRAME_ATT_FMT, data, off + N_FINGERS * HAND_FINGER_SIZE)
    return hdr, fingers, _unit(a[0:4]) + (a[4], a[5])