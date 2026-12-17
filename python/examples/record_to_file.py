"""Save 10 seconds of frames to session.csv (and its description, session.csv.meta.json), then read the file back.
Name another file to choose the format:  python record_to_file.py session.tsv   (.csv, .tsv, .txt or .jsonl)
With two devices plugged in it uses the right hand.
"""
import sys

import tarsio

path = sys.argv[1] if len(sys.argv) > 1 else "session.csv"
try:
    which = "right" if len(tarsio.find_ports()) > 1 else None
    with tarsio.connect(hand=which) as hand:
        print(f"recording 10 s from the {hand.info.hand or 'unknown'} hand to {path} ...")
        meta = hand.record(path, seconds=10)
except (tarsio.HandError, ValueError) as e:
    sys.exit(f"tarsio: {e}")
print(f"saved {meta['frames']} frames ({meta['duration_s']} s) and {path}.meta.json")

f = tarsio.read(path)
tracked = sum(fr["index"].tracked for fr in f)
print(f"read back {len(f)} frames; the index finger was tracked in {tracked} of them")
last = f[-1]
if last["index"].tracked:
    print("last index fingertip (mm):", [round(1000 * c, 1) for c in last["index"].position])
