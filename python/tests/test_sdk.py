"""Offline tests of the SDK against a scripted device (no hardware needed)."""
import math
import struct
import sys
import threading
import time
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import tarsio  # noqa: E402
from tarsio import _protocol as P  # noqa: E402

TRACK = P.HAND_F_CALIBRATED | P.HAND_F_VALID | P.HAND_F_SIGNAL | P.HAND_F_FUSED


SERIAL = "65A5-FE9C-D3E2"


def _info_payload(fw=0x000100, mode=P.MODE_READY, serial=SERIAL):
    return struct.pack(P.INFO_FMT, P.INFO_MAGIC, mode, P.INFO_PROTO_SERIAL, bytes.fromhex(serial.replace("-", "")), fw,
                       b"abc123")


def _encode(ftype, seq, payload, ver=P.VERSION):
    """P.encode, with any link format version (a newer device's)."""
    body = struct.pack("<BBHH", ver, ftype, len(payload), seq & 0xFFFF) + payload
    return P.SYNC + body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)


def _hand_payload(counter, positions, quats, track=TRACK, att_q=(1.0, 0.0, 0.0, 0.0), att_status=P.HAND_ATT_VALID):
    hdr = struct.pack(P.HAND_HDR_FMT, counter, counter * 4200, P.FRAME_VALID, 0)
    fingers = b"".join(struct.pack(P.HAND_FINGER_FMT, track, *(round(v / P.HAND_P_LSB_M) for v in positions[i]),
                                   *(round(v / P.HAND_Q_LSB) for v in quats[i])) for i in range(5))
    att = struct.pack(P.HAND_FRAME_ATT_FMT, *(round(v / P.HAND_Q_LSB) for v in att_q), att_status,
                      (counter * 4200) & 0xFFFFFFFF)
    return hdr + fingers + att


class ScriptedHand:
    """Answers INFO / PING / MEASURE / STREAM / STATUS and streams hand frames from pose(counter) while streaming."""

    def __init__(self, fw=0x000100, pose=None):
        self.fw = fw
        self.pose = pose or (lambda k: ([(0.01 * i, 0.0, 0.05) for i in range(5)], [(1.0, 0.0, 0.0, 0.0)] * 5))
        self.dec, self.out, self.lock = P.Decoder(), bytearray(), threading.Lock()
        self.streaming, self.acq, self.counter, self.log = False, 0, 0, []
        self.link_version, self.hand_extra = P.VERSION, b""     # a newer device: another link format, longer frames

    def write(self, data):
        for ftype, seq, payload in self.dec.feed(data):
            self.log.append(ftype)
            body = b""
            if ftype == P.T_INFO:
                body = _info_payload(self.fw)
            elif ftype == P.T_MEASURE:
                self.acq = payload[0]
            elif ftype == P.T_STREAM:
                self.streaming = payload[0] == P.STREAM_ON
            elif ftype == P.T_STATUS:
                body = struct.pack(P.STATUS_HEAD_FMT, 1234, self.acq)
            with self.lock:
                self.out += _encode(ftype | P.RESPONSE, seq, bytes([0]) + body, self.link_version)

    def read(self, n):
        time.sleep(0.002)
        with self.lock:
            if self.streaming:
                pos, q = self.pose(self.counter)
                self.out += _encode(P.T_HAND_FRAME, 0, _hand_payload(self.counter, pos, q) + self.hand_extra,
                                    self.link_version)
                self.counter += 1
            data, self.out[:] = bytes(self.out[:n]), self.out[n:]
        return data

    def close(self):
        self.closed = True


class SilentPort:
    """A serial port with something else on it: it never answers."""

    def write(self, data):
        pass

    def read(self, n):
        time.sleep(0.01)
        return b""

    def close(self):
        pass


class NewerDeviceTest(unittest.TestCase):
    """A device newer than this SDK (a later firmware or product) says to update the SDK, rather than leaving a bare
    timeout or "no device"."""
    UPDATE = "pip install -U tarsio-sdk"

    def test_hand_frames_it_cant_read(self):
        s = ScriptedHand()
        s.hand_extra = bytes(16)                    # a longer hand frame than this SDK knows
        with tarsio.Hand(s, port="sim") as dev:
            with self.assertRaises(tarsio.HandError) as e:
                next(dev.frames(timeout=0.5))
            self.assertIn(self.UPDATE, str(e.exception))
            with self.assertRaises(tarsio.HandError) as e:
                dev.latest(timeout=0.5)
            self.assertIn(self.UPDATE, str(e.exception))

    def test_no_frames_at_all_is_still_a_timeout(self):
        with tarsio.Hand(ScriptedHand(), port="sim", start=False) as dev:
            with self.assertRaises(tarsio.HandError) as e:
                next(dev.frames(timeout=0.3))
            self.assertIn("no frame from the device", str(e.exception))
            self.assertNotIn(self.UPDATE, str(e.exception))

    def test_a_newer_link_format(self):
        s = ScriptedHand()
        s.link_version = P.VERSION + 1
        with self.assertRaises(tarsio.HandError) as e:
            tarsio.Hand(s, port="sim")
        self.assertIn(self.UPDATE, str(e.exception))
        # found by connect(): the update message, not "no device"
        s = ScriptedHand()
        s.link_version = P.VERSION + 1
        with self.assertRaises(tarsio.HandError) as e:
            ConnectTest._connect(self, {"COM3": SilentPort(), "COM4": s})
        self.assertIn(self.UPDATE, str(e.exception))
        self.assertIn("COM4", str(e.exception))

    def test_the_decoder_skips_newer_frames_whole(self):
        d = P.Decoder()
        newer = _encode(0x44, 8, b"x" * 30, ver=P.VERSION + 1)
        damaged = bytearray(newer)
        damaged[12] ^= 1                            # not intact: noise, not a newer device
        self.assertEqual(d.feed(newer + bytes(damaged) + P.encode(0x44, 7, b"hello")), [(0x44, 7, b"hello")])
        self.assertEqual(d.newer, 1)


class SerialLikeHand(ScriptedHand):
    """A ScriptedHand with pyserial's in_waiting, logging what the SDK asks read() for."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.asked = []

    @property
    def in_waiting(self):
        with self.lock:
            return len(self.out)

    def read(self, n):
        self.asked.append(n)
        return super().read(n)


class ReadingTest(unittest.TestCase):
    def test_asks_only_for_what_has_arrived(self):
        # pyserial's read(n) waits for all n bytes or its timeout (50 ms): asking for a fixed 4096 handed the frames
        # over in ~60 ms bursts on the gloves (2026-12-13). The SDK asks for what's waiting (at least 1 byte).
        s = SerialLikeHand()
        with tarsio.Hand(s, port="sim") as dev:
            self.assertEqual(len(list(dev.frames(count=20))), 20)
        self.assertNotIn(4096, s.asked)
        self.assertLess(max(s.asked), 1024)


class ConnectTest(unittest.TestCase):
    def _connect(self, transports, **kw):
        from unittest import mock
        from tarsio import hand as H
        with mock.patch.object(H, "find_ports", lambda: sorted(transports)), \
                mock.patch.object(H, "_open_serial", lambda p: transports[p]):
            return tarsio.connect(**kw)

    def test_only_answering_ports_count(self):
        # a port with another kind of device on it doesn't make "two devices plugged in"
        dev = self._connect({"COM3": SilentPort(), "COM4": ScriptedHand()}, start=False)
        try:
            self.assertEqual(dev.info.port, "COM4")
        finally:
            dev.close()

    def test_two_devices_need_a_choice(self):
        with self.assertRaises(tarsio.HandNotFound) as e:
            self._connect({"COM3": ScriptedHand(), "COM4": ScriptedHand(fw=(2 << 24) | 0x000100)}, start=False)
        self.assertIn("2 devices", str(e.exception))
        dev = self._connect({"COM3": ScriptedHand(), "COM4": ScriptedHand(fw=(2 << 24) | 0x000100)}, hand="left",
                            start=False)
        try:
            self.assertEqual((dev.info.port, dev.info.hand), ("COM4", "left"))
        finally:
            dev.close()

    def test_a_port_another_program_holds(self):
        # Tarsio Studio has the device: the open fails with pyserial's error, which the SDK says as a HandError (the
        # CLI catches those: `tarsio info --port COM7` printed a traceback, 2026-12-17)
        import serial
        from unittest import mock
        from tarsio import hand as H
        busy = serial.SerialException("could not open port 'COM7': PermissionError(13, 'Access is denied.', None, 5)")
        with mock.patch.object(serial, "Serial", side_effect=busy):
            with self.assertRaises(tarsio.HandNotFound) as e:
                tarsio.connect("COM7", start=False)
            self.assertIn("another program", str(e.exception))
            self.assertTrue(str(e.exception).startswith("COM7: "))
            with mock.patch.object(H, "find_ports", lambda: ["COM7"]):
                with self.assertRaises(tarsio.HandNotFound) as e:
                    tarsio.connect(start=False)
            self.assertIn("no device answered on COM7 (COM7: can't open it (another program", str(e.exception))
            from tarsio import __main__ as cli
            with mock.patch("sys.stderr"):
                self.assertEqual(cli.main(["info", "--port", "COM7"]), 1)

    def test_serial_number(self):
        dev = self._connect({"COM3": ScriptedHand(), "COM4": ScriptedHand(fw=(2 << 24) | 0x000100)},
                            serial="65A5-FE9C-D3E2".lower().replace("-", ""), hand="left", start=False)
        try:
            self.assertEqual(dev.info.serial, "65A5-FE9C-D3E2")
        finally:
            dev.close()
        with self.assertRaises(tarsio.HandNotFound):
            self._connect({"COM3": ScriptedHand()}, serial="0000-0000-0000", start=False)
        # a firmware that doesn't send a serial number
        old = struct.pack(P.INFO_FMT, P.INFO_MAGIC, P.MODE_READY, 1, bytes(6), 0x000100, b"abc123")
        self.assertIsNone(P.parse_info(old)["serial"])

    def test_port_released_when_start_fails(self):
        class Refuses(ScriptedHand):
            def write(self, data):
                for ftype, seq, _p in self.dec.feed(data):
                    body = _info_payload() if ftype == P.T_INFO else b""
                    status = 7 if ftype == P.T_MEASURE else 0
                    with self.lock:
                        self.out += P.encode(ftype | P.RESPONSE, seq, bytes([status]) + body)
        port = Refuses()
        with self.assertRaises(tarsio.HandError) as e:
            self._connect({"COM5": port})
        self.assertIn("refused to start measuring", str(e.exception))
        self.assertTrue(getattr(port, "closed", False))
        port2 = Refuses()
        with self.assertRaises(tarsio.HandError):
            tarsio.Hand(port2, port="sim")
        self.assertTrue(getattr(port2, "closed", False))


class SdkTest(unittest.TestCase):
    def test_framing_round_trip_and_resync(self):
        d = P.Decoder()
        good = P.encode(0x44, 7, b"hello")
        bad = bytearray(P.encode(0x44, 8, b"x" * 30))
        bad[12] ^= 1
        self.assertEqual(d.feed(b"\x00\xA5" + bytes(bad) + good), [(0x44, 7, b"hello")])
        self.assertEqual(d.crc_errors, 1)

    def test_connect_stream_and_frame_contents(self):
        s = ScriptedHand()
        with tarsio.Hand(s, port="sim") as dev:
            self.assertEqual(dev.info.hand, "right")
            self.assertEqual(dev.info.firmware, "0.1.0")
            self.assertEqual(dev.info.serial, SERIAL)
            self.assertRegex(dev.info.serial, r"^[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}$")
            frames = list(dev.frames(count=50))
            f = frames[-1]
            self.assertTrue(f.valid)
            self.assertEqual(list(f.fingers), list(tarsio.FINGER_NAMES))
            self.assertTrue(f["index"].tracked and f["index"].fused)
            self.assertEqual(f["index"].number, 2)
            self.assertAlmostEqual(f["index"].position[0], 0.0)
            self.assertAlmostEqual(f["thumb"].position[0], 0.04)
            self.assertEqual(f.hand.orientation, (1.0, 0.0, 0.0, 0.0))
            self.assertEqual(dev.status(), {"uptime_ms": 1234, "state": "running"})
        self.assertIn(P.T_STREAM, s.log)
        self.assertFalse(s.streaming)                                      # close() stopped the stream

    def test_hand_orientation_absent_until_valid(self):
        def pose(k):
            return [(0.0, 0.0, 0.05)] * 5, [(1.0, 0.0, 0.0, 0.0)] * 5
        class S(ScriptedHand):
            def read(self, n):
                time.sleep(0.002)
                with self.lock:
                    if self.streaming:
                        pos, q = self.pose(self.counter)
                        att_ok = self.counter >= 10          # orientation not valid for the first frames
                        self.out += P.encode(P.T_HAND_FRAME, 0, _hand_payload(
                            self.counter, pos, q, att_status=P.HAND_ATT_VALID if att_ok else 0))
                        self.counter += 1
                    data, self.out[:] = bytes(self.out[:n]), self.out[n:]
                return data
        with tarsio.Hand(S(pose=pose), port="sim") as dev:
            frames = list(dev.frames(count=20))
        self.assertIsNone(frames[0].hand.orientation)
        self.assertIsNotNone(frames[-1].hand.orientation)

    def test_left_hand_from_the_firmware_version(self):
        with tarsio.Hand(ScriptedHand(fw=(2 << 24) | 0x000100), port="sim", start=False) as dev:
            self.assertEqual(dev.info.hand, "left")

    def test_fingers_named_and_numbered_the_same_on_both_hands(self):
        # the scripted device sends its five slots at x = 10 mm * slot; each hand's slots map to its own fingers
        for fw, hand, s0, s3 in ((0x000100, "right", "index", "pinky"), ((2 << 24) | 0x000100, "left", "pinky", "index")):
            with tarsio.Hand(ScriptedHand(fw=fw), port="sim") as dev:
                f = next(x for x in dev.frames(count=50, timeout=5) if x.valid)
                self.assertAlmostEqual(f[s0].position[0], 0.0, places=6, msg=hand)
                self.assertAlmostEqual(f[s3].position[0], 0.03, places=6, msg=hand)
                self.assertAlmostEqual(f["thumb"].position[0], 0.04, places=6, msg=hand)
                self.assertEqual(list(f.fingers), list(tarsio.FINGER_NAMES))
                self.assertEqual([x.number for x in f], [1, 2, 3, 4, 5], hand)
        self.assertEqual(tarsio.FINGER_NUMBERS, {"thumb": 1, "index": 2, "middle": 3, "ring": 4, "pinky": 5})

    def test_rezero_then_zeroed_values(self):
        bent = {"on": False}

        def pose(k):
            ang = math.radians(30) if bent["on"] else 0.0
            q = (math.cos(ang / 2), math.sin(ang / 2), 0.0, 0.0)
            return [(0.01 * i, 0.002 if bent["on"] else 0.0, 0.05) for i in range(5)], [q] * 5

        with tarsio.Hand(ScriptedHand(pose=pose), port="sim") as dev:
            z = dev.rezero(hold_s=0.3)
            self.assertEqual(sorted(z.fingers), sorted(tarsio.FINGER_NAMES))
            self.assertIsNotNone(z.orientation)
            bent["on"] = True
            f = list(dev.frames(count=20))[-1]
            self.assertAlmostEqual(f["middle"].position_zeroed[1], 0.002, places=6)
            qz = f["middle"].quaternion_zeroed
            self.assertAlmostEqual(math.degrees(2 * math.acos(qz[0])), 30.0, delta=0.01)   # int16 q steps
            dev.clear_zero()
            self.assertIsNone(list(dev.frames(count=2))[-1]["middle"].quaternion_zeroed)

    def test_rezero_refuses_a_moving_hand(self):
        def pose(k):
            return [(0.01 * i, 0.001 * (k % 40), 0.05) for i in range(5)], [(1.0, 0.0, 0.0, 0.0)] * 5   # 4 cm sweeps
        with tarsio.Hand(ScriptedHand(pose=pose), port="sim") as dev:
            with self.assertRaises(tarsio.RezeroError) as e:
                dev.rezero(hold_s=0.3, timeout_s=1.0)
            self.assertIn("still", str(e.exception))

    def test_idle_and_wake(self):
        s = ScriptedHand()
        with tarsio.Hand(s, port="sim") as dev:
            dev.idle()
            self.assertEqual((s.streaming, s.acq), (False, 0))
            dev.wake()
            self.assertEqual((s.streaming, s.acq), (True, 1))
            self.assertEqual(len(list(dev.frames(count=5))), 5)

    def test_not_ready_refused(self):
        class NotReady(ScriptedHand):
            def write(self, data):
                for ftype, seq, _p in self.dec.feed(data):
                    with self.lock:
                        self.out += P.encode(ftype | P.RESPONSE, seq, b"\x00" + _info_payload(mode=0))
        with self.assertRaises(tarsio.HandError) as e:
            tarsio.Hand(NotReady(), port="sim")
        self.assertIn("isn't ready", str(e.exception))


def _fd(counter, *, valid=True, tracked=("thumb", "index", "middle", "ring", "pinky"), us=None, dropped=0, joints=None,
        points=None):
    """A frame as the file format's nested dict (what tarsio.files.frame_dict gives)."""
    fingers = {}
    for i, n in enumerate(tarsio.FINGER_NAMES):
        fingers[n] = {"tracked": n in tracked, "position": (0.01 * i, 0.02, 0.0512341), "quaternion": (1.0, 0.0, 0.0, 0.0),
                      "calibrated": True, "signal": True, "fused": n in tracked, "metal": False, "held": False,
                      "no_imu": False}
        if joints:
            fingers[n]["joints_deg"] = joints.get(n)
        if points:
            fingers[n]["joint_positions"] = points.get(n)
    return {"counter": counter, "device_time_us": counter * 4200 if us is None else us, "valid": valid,
            "dropped_before": dropped, "button_held": False, "button_presses": 3,
            "hand": {"orientation": (0.70710678, 0.70710678, 0.0, 0.0), "still": True}, "fingers": fingers}


class FilesTest(unittest.TestCase):
    """Recording to CSV / TSV / JSON Lines, reading back, converting (tarsio.export, tarsio.files)."""

    def setUp(self):
        import tempfile
        self.dir = Path(tempfile.mkdtemp(prefix="tarsio_files_"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_record_and_read_back_in_each_format(self):
        X = tarsio.export
        for name in ("s.csv", "s.tsv", "s.txt", "s.jsonl"):
            path = self.dir / name
            with tarsio.Hand(ScriptedHand(), port="sim") as dev:
                meta = dev.record(path, count=40)
            self.assertEqual(meta["frames"], 40, name)
            self.assertTrue(meta["complete"])
            self.assertEqual(meta["device"], {"serial": SERIAL, "hand": "right", "firmware": "0.1.0"})
            self.assertEqual(meta["format"], X.format_of(path))
            self.assertEqual(X.read_meta(path), meta)
            f = tarsio.read(path)
            self.assertEqual(len(f), 40, name)
            self.assertEqual(f.hand, "right")
            fr = f[5]
            self.assertIsInstance(fr, tarsio.Frame)
            self.assertAlmostEqual(fr["thumb"].position[0], 0.04, places=6)
            self.assertEqual(fr["index"].number, 2)
            self.assertTrue(fr["index"].tracked and fr["index"].fused)
            self.assertEqual(fr.hand.orientation, (1.0, 0.0, 0.0, 0.0))
            self.assertAlmostEqual(f[1].time_s - f[0].time_s, 0.0042, places=6)
            self.assertAlmostEqual(fr.unix_time - (meta["start_unix"] + fr.time_s), 0.0, places=5)
            self.assertLess(abs(fr.unix_time - time.time()), 60)
            if path.suffix != ".jsonl":
                header = path.read_text().splitlines()[0].split("," if path.suffix == ".csv" else "\t")
                self.assertEqual(header, [c["name"] for c in meta["columns"]])
                self.assertNotIn("_zeroed", " ".join(header))      # not re-zeroed: no zeroed columns
                self.assertNotIn("_deg", " ".join(header))         # the SDK has no joint angles

    def test_write_read_round_trip_with_every_option(self):
        X = tarsio.export
        joints = {"index": {"abd": 1.25, "mcp": 40.0, "pip": 30.5, "dip": 20.333}, "thumb": {"abd": -3.0, "cmc": 5.0,
                  "mcp": 7.0, "ip": None}}
        points = {"index": {"mcp": (0.01, 0.02, 0.0), "pip": (0.011, 0.06, -0.005), "dip": None, "tip": (0.0123456, 0.09, -0.02)}}
        frames = [_fd(k, joints=joints, points=points) for k in range(10)]
        for k in range(10):
            for n in tarsio.FINGER_NAMES:
                frames[k]["fingers"][n]["position_zeroed"] = (0.001, -0.002, 0.0)
                frames[k]["fingers"][n]["quaternion_zeroed"] = (1.0, 0.0, 0.0, 0.0)
            frames[k]["hand"]["orientation_zeroed"] = (1.0, 0.0, 0.0, 0.0)
        for name in ("a.csv", "a.tsv", "a.jsonl"):
            X.write(frames, self.dir / name, zeroed=True, joints=True, joint_positions=True, start_unix=1.7e9)
            meta, back = X.read(self.dir / name)
            want = [X.normalize(dict(f, time_s=0.0042 * k, unix_time=1.7e9 + 0.0042 * k), zeroed=True, joints=True,
                                joint_positions=True) for k, f in enumerate(frames)]
            self.assertEqual(back, want, name)
            self.assertEqual(back[3]["fingers"]["index"]["joints_deg"]["dip"], 20.333)
            self.assertIsNone(back[3]["fingers"]["thumb"]["joints_deg"]["ip"])
            self.assertIsNone(back[3]["fingers"]["middle"]["joints_deg"])            # none for the middle finger
            self.assertEqual(back[3]["fingers"]["ring"]["position_zeroed"], [0.001, -0.002, 0.0])
            self.assertEqual(len(meta["columns"]), len(X.columns(True, True, True)))
            self.assertEqual(back[3]["fingers"]["index"]["joint_positions"],
                             {"mcp": [0.01, 0.02, 0.0], "pip": [0.011, 0.06, -0.005], "dip": None, "tip": [0.012346, 0.09, -0.02]})
            self.assertIsNone(back[3]["fingers"]["ring"]["joint_positions"])
            f = tarsio.read(self.dir / name)
            self.assertEqual(f[3]["index"].joint_positions["tip"], (0.012346, 0.09, -0.02))
            self.assertEqual(f[3]["index"].joints_deg["mcp"], 40.0)
            self.assertIsNone(f[3]["ring"].joint_positions)

    def test_untracked_fingers_and_warmup_frames(self):
        X = tarsio.export
        frames = [_fd(0, valid=False), _fd(1, valid=False), _fd(2, tracked=("index",)), _fd(3)]
        meta = X.write(frames, self.dir / "w.csv")
        self.assertEqual((meta["frames"], meta["warmup_frames_left_out"]), (2, 2))
        rows = (self.dir / "w.csv").read_text().splitlines()
        head = rows[0].split(",")
        first = dict(zip(head, rows[1].split(",")))
        self.assertEqual(first["counter"], "2")
        self.assertEqual(first["thumb_tracked"], "0")
        self.assertEqual((first["thumb_x_m"], first["thumb_qw"]), ("", ""))       # empty cells, not stale values
        self.assertEqual(first["index_x_m"], "0.01")
        self.assertEqual(first["index_z_m"], "0.051234")                           # 1 um
        self.assertEqual(first["thumb_calibrated"], "1")
        self.assertEqual(first["time_s"], "0.0084")                               # from the first frame given
        _, back = X.read(self.dir / "w.csv")
        self.assertIsNone(back[0]["fingers"]["thumb"]["position"])
        self.assertEqual(back[1]["fingers"]["thumb"]["position"], [0.0, 0.02, 0.051234])
        meta = X.write(frames, self.dir / "k.csv", keep_invalid=True)
        self.assertEqual(meta["frames"], 4)
        f = tarsio.read(self.dir / "w.csv")
        self.assertIsNone(f[0]["thumb"].position)
        self.assertFalse(f[0]["thumb"].tracked)

    def test_every_nth_frame_keeps_the_link_drops(self):
        X = tarsio.export
        frames = [_fd(k, dropped=1 if k == 4 else 0) for k in range(9)]
        meta = X.write(frames, self.dir / "e.jsonl", every=3)
        _, back = X.read(self.dir / "e.jsonl")
        self.assertEqual([f["counter"] for f in back], [0, 3, 6])
        self.assertEqual([f["dropped_before"] for f in back], [0, 0, 1])           # frame 4's drop, on frame 6
        self.assertAlmostEqual(meta["frame_period_s"], 0.0126)

    def test_time_runs_on_across_the_clock_wrap(self):
        X = tarsio.export
        start = (1 << 32) - 8400
        frames = [_fd(k, us=(start + 4200 * k) & 0xFFFFFFFF) for k in range(5)]
        X.write(frames, self.dir / "t.csv")
        _, back = X.read(self.dir / "t.csv")
        self.assertEqual([f["time_s"] for f in back], [0.0, 0.0042, 0.0084, 0.0126, 0.0168])
        self.assertEqual(back[3]["device_time_us"], 4200)

    def test_convert_between_formats(self):
        from tarsio.__main__ import main
        X = tarsio.export
        frames = [_fd(k) for k in range(6)]
        X.write(frames, self.dir / "c.csv", start_unix=1.7e9, device={"serial": "AB12-CD34-EF56", "hand": "left"})
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["convert", str(self.dir / "c.csv"), "-o", str(self.dir / "c.jsonl")]), 0)
        self.assertIn("wrote 6 frames", out.getvalue())
        X.convert(self.dir / "c.jsonl", self.dir / "c.txt", every=2)
        a, b, c = (X.read(self.dir / n) for n in ("c.csv", "c.jsonl", "c.txt"))
        self.assertEqual(a[1], b[1])
        self.assertEqual(c[1], a[1][::2])
        self.assertEqual(c[0]["device"], {"serial": "AB12-CD34-EF56", "hand": "left"})
        self.assertEqual(c[0]["format"], "tsv")
        self.assertEqual(c[0]["details"]["converted_from"], "c.jsonl")
        self.assertEqual(tarsio.read(self.dir / "c.txt")[0]["index"].number, 2)

    def test_save_and_recorder(self):
        with tarsio.Hand(ScriptedHand(), port="sim") as dev:
            kept = list(dev.frames(count=12))
            meta = tarsio.save(kept, self.dir / "kept.tsv", info=dev.info)
            with dev.recorder(self.dir / "bg.csv") as rec:
                list(dev.frames(count=15))
            self.assertGreaterEqual(rec.frames, 15)
        self.assertEqual(meta["frames"], 12)
        back = tarsio.read(self.dir / "kept.tsv")
        self.assertEqual([f.counter for f in back], [f.counter for f in kept])
        self.assertEqual(back[3]["ring"].position, tuple(round(v, 6) for v in kept[3]["ring"].position))
        self.assertEqual(tarsio.export.read_meta(self.dir / "bg.csv")["frames"], rec.frames)
        again = tarsio.save(back, self.dir / "again.jsonl")      # frames read from a file keep their times
        self.assertEqual(again["start_unix"], None)
        self.assertEqual(tarsio.read(self.dir / "again.jsonl")[3].unix_time, back[3].unix_time)

    def test_format_names(self):
        X = tarsio.export
        self.assertEqual([X.format_of(f"x{s}") for s in (".csv", ".TSV", ".txt", ".jsonl")], ["csv", "tsv", "tsv", "jsonl"])
        self.assertEqual(X.format_of("x.dat", "txt"), "tsv")
        for bad in ("x.json", "x.xlsx", "x"):
            with self.assertRaises(ValueError):
                X.format_of(bad)
        with self.assertRaises(ValueError):
            X.format_of("x.csv", "xml")

    def test_export_module_is_stdlib_only(self):
        # export.py stands alone: it imports nothing from its package or outside the standard library
        import ast
        tree = ast.parse((Path(tarsio.__file__).parent / "export.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "no relative imports")
                self.assertIn(node.module.split(".")[0], ("__future__", "collections", "pathlib"))
            elif isinstance(node, ast.Import):
                for a in node.names:
                    self.assertIn(a.name, ("csv", "json", "math", "os", "time"))


class RecordingTest(unittest.TestCase):
    """Recording for as long as you like: hand.start_recording / stop_recording, tarsio.start_recording for several
    hands, a stop when the disk is full."""

    LEFT_FW = (2 << 24) | 0x000100

    def setUp(self):
        import tempfile
        self.dir = Path(tempfile.mkdtemp(prefix="tarsio_rec_"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_start_and_stop(self):
        with tarsio.Hand(ScriptedHand(), port="sim") as dev:
            rec = dev.start_recording(self.dir / "s.csv")
            self.assertIs(dev.recording, rec)
            time.sleep(0.3)
            n = rec.frames
            time.sleep(0.3)
            self.assertTrue(rec.running)
            self.assertGreater(rec.frames, n)                       # no timer: it goes on
            with self.assertRaises(tarsio.RecordingError):          # one at a time per hand
                dev.start_recording(self.dir / "other.csv")
            meta = dev.stop_recording()
            self.assertFalse(rec.running)
            self.assertIsNone(dev.recording)
            self.assertEqual(rec.stop_reason, "stopped")
            self.assertEqual(meta["details"]["stop_reason"], "stopped")
            self.assertEqual(meta["frames"], rec.frames)
            self.assertEqual(len(tarsio.read(self.dir / "s.csv")), rec.frames)
            self.assertIsNone(dev.stop_recording())                   # none running: nothing to stop
            dev.start_recording(self.dir / "s2.csv").stop()           # the next one starts at once

    def test_a_timer_or_a_count(self):
        with tarsio.Hand(ScriptedHand(), port="sim") as dev:
            stopped = []
            rec = dev.start_recording(self.dir / "t.csv", seconds=0.4, on_stop=stopped.append)
            self.assertTrue(rec.wait(5))
            self.assertEqual((rec.stop_reason, stopped), ("seconds", [rec]))
            self.assertIsNone(dev.recording)
            rec = dev.start_recording(self.dir / "c.tsv", count=50)
            self.assertTrue(rec.wait(5))
            self.assertEqual((rec.stop_reason, rec.frames), ("count", 50))
            self.assertEqual(tarsio.export.read_meta(self.dir / "c.tsv")["frames"], 50)

    def test_a_full_disk_stops_it(self):
        from unittest import mock
        from tarsio import files as F
        free = [10_000.0]
        with mock.patch.object(F, "free_mb", lambda path: free[0]), tarsio.Hand(ScriptedHand(), port="sim") as dev:
            stopped = []
            rec = dev.start_recording(self.dir / "d.csv", on_stop=stopped.append)
            time.sleep(0.3)
            free[0] = 150.0                                         # under the 200 MB a recording leaves free
            self.assertTrue(rec.wait(5))
            self.assertEqual((rec.stop_reason, stopped), ("disk full", [rec]))
            meta = rec.stop()                                       # not an error: the file is finished and kept
            self.assertEqual(meta["details"]["stop_reason"], "disk full")
            self.assertEqual(len(tarsio.read(self.dir / "d.csv")), meta["frames"])
            for start in (lambda: dev.start_recording(self.dir / "e.csv"), lambda: dev.record(self.dir / "e.csv", 1)):
                with self.assertRaises(tarsio.RecordingError):      # too full to start
                    start()
            self.assertFalse((self.dir / "e.csv").exists())
            free[0] = 10_000.0                                      # the blocking record() stops too
            threading.Timer(0.3, lambda: free.__setitem__(0, 150.0)).start()
            meta = dev.record(self.dir / "f.csv", seconds=10)
            self.assertEqual(meta["details"]["stop_reason"], "disk full")
            meta = dev.record(self.dir / "dev.csv", seconds=10, min_free_mb=0)      # (0: no limit)
            self.assertEqual(meta["details"]["stop_reason"], "seconds")

    def test_a_write_the_disk_refuses(self):
        import errno

        def full(_nf):
            raise OSError(errno.ENOSPC, "No space left on device")

        def bad(_nf):
            raise ValueError("bad frame")
        with tarsio.Hand(ScriptedHand(), port="sim") as dev:
            rec = dev.start_recording(self.dir / "w.csv")
            time.sleep(0.2)
            rec._w.write = full
            self.assertTrue(rec.wait(5))
            self.assertEqual(rec.stop_reason, "disk full")
            self.assertIsNotNone(rec.stop())
            rec = dev.start_recording(self.dir / "x.csv")
            rec._w.write = bad
            self.assertTrue(rec.wait(5))
            self.assertEqual(rec.stop_reason, "error")
            with self.assertRaises(ValueError):
                rec.stop()

    def test_both_hands(self):
        with tarsio.Hand(ScriptedHand(fw=self.LEFT_FW), port="sim-l") as left, \
                tarsio.Hand(ScriptedHand(), port="sim-r") as right:
            recs = tarsio.start_recording([left, right], self.dir / "both.csv")
            self.assertEqual(sorted(recs), ["left", "right"])
            self.assertEqual((recs["left"].path.name, recs["right"].path.name), ("both_left.csv", "both_right.csv"))
            time.sleep(0.3)
            meta_l = left.stop_recording()                         # either hand on its own
            self.assertFalse(recs["left"].running)
            self.assertTrue(recs["right"].running and recs.running)
            time.sleep(0.2)
            metas = recs.stop()                                     # then the rest
            self.assertFalse(recs.running)
            self.assertEqual(metas["left"], meta_l)
            self.assertEqual(metas["right"]["device"]["hand"], "right")
            self.assertEqual(tarsio.read(self.dir / "both_left.csv").meta["device"]["hand"], "left")
            recs = tarsio.start_recording([left, right], self.dir / "t.tsv", seconds=0.3)      # a timer for both
            self.assertTrue(recs.wait(5))
            self.assertEqual({r.stop_reason for r in recs.values()}, {"seconds"})
            with tarsio.start_recording([left, right], self.dir / "w.csv") as recs:           # a with block
                time.sleep(0.1)
            self.assertFalse(recs.running)

    def test_closing_the_hand_finishes_its_recording(self):
        dev = tarsio.Hand(ScriptedHand(), port="sim")
        rec = dev.start_recording(self.dir / "c.csv")
        time.sleep(0.2)
        dev.close()
        self.assertEqual(rec.stop_reason, "stopped")
        self.assertEqual(tarsio.export.read_meta(self.dir / "c.csv")["frames"], rec.frames)

    def test_record_both_from_the_command_line(self):
        import contextlib
        import io
        from unittest import mock
        from tarsio import __main__ as cli
        devices = {"left": ScriptedHand(fw=self.LEFT_FW), "right": ScriptedHand()}
        out = io.StringIO()
        with mock.patch.object(cli, "connect", lambda hand=None, **kw: tarsio.Hand(devices[hand], port=f"sim-{hand}")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["record", "--hand", "both", "-o", str(self.dir / "cli.csv"), "--seconds", "0.3"])
        self.assertEqual(code, 0)
        self.assertIn("cli_left.csv", out.getvalue())
        self.assertIn("cli_right.csv", out.getvalue())
        self.assertGreater(tarsio.export.read_meta(self.dir / "cli_right.csv")["frames"], 0)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.main(["stream", "--hand", "both"])



def _accuracy_payload(pos, rep, ang, when=1765000000, fused=True, valid=True):
    nan = float("nan")
    return struct.pack(P.ACCURACY_FMT, P.ACC_VALID if valid else 0, P.ACC_ANGLE_FUSED if fused else 0, when,
                       nan if pos is None else pos, nan if rep is None else rep, nan if ang is None else ang)


class AccuracyHand(ScriptedHand):
    """A ScriptedHand that keeps accuracy figures per finger slot (figures: slot -> payload), or refuses the command
    as an older firmware does (unknown=True)."""

    def __init__(self, figures=None, unknown=False, **kw):
        super().__init__(**kw)
        self.figures, self.unknown, self.asked = figures or {}, unknown, []

    def write(self, data):
        rest = bytearray()
        for ftype, seq, payload in P.Decoder().feed(data):
            if ftype != P.T_ACCURACY:
                rest += P.encode(ftype, seq, payload)
                continue
            self.asked.append(payload[0])
            status = P.STATUS_UNKNOWN if self.unknown else 0
            body = b"" if self.unknown else self.figures.get(payload[0], _accuracy_payload(None, None, None, valid=False))
            with self.lock:
                self.out += _encode(ftype | P.RESPONSE, seq, bytes([status]) + body, self.link_version)
        if rest:
            super().write(bytes(rest))


class AccuracyTest(unittest.TestCase):
    """Hand.accuracy(): each fingertip's accuracy figures, measured at its calibration and kept on the device."""

    def test_figures_by_finger_name(self):
        # right hand: slot 0 is the index, slot 4 the thumb; slot 2 (middle) has no figures; slot 1 lacks repeatability
        s = AccuracyHand({0: _accuracy_payload(18.0, 6.5, 0.31), 1: _accuracy_payload(22.0, None, 0.42, fused=False),
                          3: _accuracy_payload(25.0, 7.0, 0.5), 4: _accuracy_payload(30.0, 9.0, 0.8)})
        with tarsio.Hand(s, port="sim", start=False) as dev:
            acc = dev.accuracy()
            self.assertEqual(list(acc), list(tarsio.FINGER_NAMES))
            self.assertIsInstance(acc["index"], tarsio.Accuracy)
            self.assertAlmostEqual(acc["index"].position_um, 18.0)
            self.assertAlmostEqual(acc["index"].angle_deg, 0.31, places=5)
            self.assertTrue(acc["index"].angle_fused)
            self.assertIsNone(acc["middle"].repeatability_um)
            self.assertFalse(acc["middle"].angle_fused)
            self.assertIsNone(acc["ring"])
            self.assertAlmostEqual(acc["thumb"].position_um, 30.0)
            self.assertEqual(acc["pinky"].calibrated_at.year, 2025)
            dev.accuracy()                                  # read once per connection
            self.assertEqual(s.asked, [0, 1, 2, 3, 4])

    def test_left_hand_slots(self):
        s = AccuracyHand({0: _accuracy_payload(11.0, 1.0, 0.1)}, fw=(2 << 24) | 0x000100)
        with tarsio.Hand(s, port="sim", start=False) as dev:
            acc = dev.accuracy()
            self.assertAlmostEqual(acc["pinky"].position_um, 11.0)      # left hand: slot 0 is the pinky
            self.assertIsNone(acc["index"])

    def test_older_firmware(self):
        with tarsio.Hand(AccuracyHand(unknown=True), port="sim", start=False) as dev:
            self.assertEqual(dev.accuracy(), {n: None for n in tarsio.FINGER_NAMES})

    def test_recording_carries_the_figures(self):
        import tempfile
        s = AccuracyHand({0: _accuracy_payload(18.0, 6.5, 0.31)})
        with tempfile.TemporaryDirectory() as d, tarsio.Hand(s, port="sim") as dev:
            meta = dev.record(Path(d) / "a.csv", count=3)
            acc = meta["device"]["accuracy"]
            self.assertAlmostEqual(acc["index"]["position_um"], 18.0)
            self.assertIsNone(acc["thumb"])
            self.assertEqual(tarsio.read(Path(d) / "a.csv").meta["device"]["accuracy"], acc)
            rec = dev.start_recording(Path(d) / "b.jsonl", count=3)
            rec.wait()
            self.assertIn("accuracy", rec.stop()["device"])

    def test_no_figures_no_entry(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, tarsio.Hand(AccuracyHand(unknown=True), port="sim") as dev:
            self.assertNotIn("accuracy", dev.record(Path(d) / "a.csv", count=3)["device"])

    def test_cli_lines(self):
        from tarsio.__main__ import _accuracy_lines
        acc = {n: None for n in tarsio.FINGER_NAMES}
        self.assertIn("no accuracy figures", _accuracy_lines(acc))
        acc["index"] = tarsio.Accuracy("index", 18.4, None, 0.314, True, 1765000000)
        out = _accuracy_lines(acc)
        self.assertIn("18 um rms", out)
        self.assertIn("0.31 deg rms", out)


if __name__ == "__main__":
    unittest.main()
