"""Command line: `tarsio info | stream | record | convert | rezero | idle | wake` (or python -m tarsio ...).

    tarsio info                                   the device, its status and each fingertip's measured accuracy
    tarsio record -o session.csv --seconds 30     record frames to a file (.csv, .tsv, .txt or .jsonl; Ctrl+C stops)
    tarsio record -o session.csv --hand both      both hands until Ctrl+C: session_left.csv and session_right.csv
    tarsio convert session.csv -o session.jsonl   write a frame file again in another format
    tarsio rezero -o zero.json                    re-zero and save it (hand.load_zero("zero.json") uses it later)
"""
from __future__ import annotations

import argparse
import json
import sys

from . import FINGER_NAMES, HandError, connect, find_ports
from . import export as X


def _wrote(meta: dict, path) -> str:
    """The line a finished recording prints: its frames and files, and why it stopped when the disk was full."""
    line = f"wrote {meta.get('frames', 0)} frames to {path} (and {X.meta_path(path).name})"
    if (meta.get("details") or {}).get("stop_reason") == "disk full":
        line += "; it stopped because the disk was nearly full"
    return line


def _record_both(a) -> int:
    """record --hand both: the left and the right hand at once, a file each, until Ctrl+C (or --seconds)."""
    from . import start_recording
    hands = []
    try:
        for side in ("left", "right"):
            hands.append(connect(hand=side))
        recs = start_recording(hands, a.output, a.format, seconds=a.seconds, every=a.every,
                               keep_invalid=a.keep_invalid)
        how = f"for {a.seconds:g} s" if a.seconds is not None else "until Ctrl+C"
        print(f"recording to {' and '.join(str(r.path) for r in recs.values())} {how} ...", file=sys.stderr,
              flush=True)
        try:
            while not recs.wait(0.25):                   # (a timeout: Ctrl+C gets through on Windows too)
                pass
        except KeyboardInterrupt:
            pass
        recs.stop()
        for rec in recs.values():
            print(_wrote(rec.meta or {}, rec.path))
    except (HandError, OSError) as e:
        print(f"tarsio: {e}", file=sys.stderr)
        return 1
    finally:
        for h in hands:
            h.close()
    return 0


def _accuracy_lines(acc: dict) -> str:
    """hand.accuracy() as lines: each finger's accuracy measured at its calibration, and when."""
    if not any(acc.values()):
        return "accuracy: the device holds no accuracy figures"
    rows = ["accuracy (measured at calibration):"]
    for n, x in acc.items():
        if x is None:
            rows.append(f"  {n:<6}  --")
            continue
        pos = f"{x.position_um:.0f} um rms" if x.position_um is not None else "-- um"
        ang = f"{x.angle_deg:.2f} deg rms" if x.angle_deg is not None else "-- deg"
        rows.append(f"  {n:<6}  {pos:>11}  {ang:>13}  calibrated {x.calibrated_at:%Y-%m-%d}")
    return "\n".join(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tarsio", description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("info", "stream", "record", "convert", "rezero", "idle", "wake"))
    ap.add_argument("input", nargs="?", help="convert: the frame file to convert")
    ap.add_argument("--port", help="serial port (default: the plugged-in device)")
    ap.add_argument("--hand", choices=("left", "right", "both"),
                    help="with two devices plugged in: which one (info, idle and wake act on every device without it); "
                         "record: both records both hands, a file each")
    ap.add_argument("--seconds", type=float, default=None,
                    help="stream: how long (default 5); record: how long (default: until Ctrl+C)")
    ap.add_argument("-o", "--output", help="record, convert: the file to write (.csv, .tsv, .txt or .jsonl); "
                    "rezero: save the zero to this JSON file")
    ap.add_argument("--format", choices=("csv", "tsv", "jsonl"), help="record, convert: the format (default: by "
                    "the output's suffix)")
    ap.add_argument("--every", type=int, default=1, help="record, convert: keep every Nth frame")
    ap.add_argument("--keep-invalid", action="store_true", help="record: keep the warm-up frames (valid = 0)")
    ap.add_argument("--rate", type=int, default=30, help="stream: frames per second to print")
    ap.add_argument("--json", action="store_true", help="stream: one JSON object per frame")
    a = ap.parse_args(argv)
    if a.command == "convert" and not a.input:
        ap.error("convert needs the file to convert: tarsio convert session.csv -o session.jsonl")
    if a.command in ("record", "convert") and not a.output:
        ap.error(f"{a.command} needs -o FILE")
    if a.command == "convert":
        try:
            meta = X.convert(a.input, a.output, a.format, every=a.every)
        except (OSError, ValueError) as e:
            print(f"tarsio: {e}", file=sys.stderr)
            return 1
        print(f"wrote {meta['frames']} frames to {a.output} (and {X.meta_path(a.output).name})")
        return 0
    if a.command == "record":
        try:
            X.format_of(a.output, a.format)
        except ValueError as e:
            ap.error(str(e))
        if a.hand == "both":
            return _record_both(a)
    if a.hand == "both":
        ap.error("--hand both only works with record")
    # info, idle and wake act on every plugged-in device unless one is named
    if a.command in ("info", "idle", "wake") and a.port is None and a.hand is None:
        ports = find_ports()
        if len(ports) > 1:
            return max(main([a.command, "--port", p]) for p in ports)
    elif a.port is None and a.hand is None and len(find_ports()) > 1:
        # stream / record / rezero with several devices: the right hand, as the examples do
        print(f"tarsio: {len(find_ports())} devices are plugged in: using the right hand (add --hand left for the "
              "other one)", file=sys.stderr)
        a.hand = "right"
    try:
        with connect(a.port, hand=a.hand, start=a.command in ("stream", "record", "rezero", "wake"),
                     rate_hz=a.rate if a.command == "stream" else None) as dev:
            if a.command == "info":
                print(dev.info)
                print(dev.status())
                print(_accuracy_lines(dev.accuracy()))
            elif a.command == "stream":
                for f in dev.frames(seconds=5.0 if a.seconds is None else a.seconds):
                    if a.json:
                        print(json.dumps(f.to_dict()), flush=True)
                        continue
                    cells = []
                    for n in FINGER_NAMES:
                        x = f[n]
                        cells.append(f"{n} " + (" ".join(f"{1e3 * c:6.1f}" for c in x.position) if x.tracked else "   --  "))
                    print(f"#{f.counter:7d}  " + " | ".join(cells), flush=True)
            elif a.command == "record":
                how = f"for {a.seconds:g} s" if a.seconds is not None else "until Ctrl+C"
                print(f"recording to {a.output} {how} ...", file=sys.stderr, flush=True)
                try:
                    meta = dev.record(a.output, seconds=a.seconds, format=a.format, every=a.every,
                                    keep_invalid=a.keep_invalid)
                except KeyboardInterrupt:
                    meta = X.read_meta(a.output)
                print(_wrote(meta, a.output))
            elif a.command == "rezero":
                print("hold the hand flat and still ...", flush=True)
                z = dev.rezero()
                print(f"re-zeroed on {', '.join(z.fingers)}")
                if a.output:
                    dev.save_zero(a.output)
                    print(f"saved to {a.output}: hand.load_zero({a.output!r}) uses it in your program")
                else:
                    print("(the zero ends with this command: add -o zero.json to keep it for your program)")
            elif a.command == "idle":
                dev.idle()
                print(f"{dev.info.port} ({dev.info.hand or 'unknown'} hand): idle")
            elif a.command == "wake":
                print(f"{dev.info.port} ({dev.info.hand or 'unknown'} hand): awake")
    except HandError as e:
        print(f"tarsio: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
