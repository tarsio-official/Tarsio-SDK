"""Print the index fingertip and the hand orientation for 10 seconds.
With two devices plugged in it uses the right hand; for the left one:  python stream_poses.py left
"""
import sys

import tarsio


def open_device():
    """The device to use: the hand named on the command line (right / left), else the only one plugged in, else
    the right hand."""
    side = sys.argv[1].lower() if len(sys.argv) > 1 else None
    if side not in (None, "right", "left"):
        sys.exit(f"usage: python {sys.argv[0]} [right | left]")
    try:
        if side is None and len(tarsio.find_ports()) > 1:
            print(f"{len(tarsio.find_ports())} devices are plugged in: using the right hand "
                  f"(run  python {sys.argv[0]} left  for the left one)")
            side = "right"
        return tarsio.connect(hand=side)
    except tarsio.HandError as e:
        sys.exit(f"tarsio: {e}")


with open_device() as hand:
    print("connected:", hand.info)
    for frame in hand.frames(seconds=10):
        if frame.counter % 24:                   # ~10 lines a second
            continue
        idx = frame["index"]
        pos = " ".join(f"{1000 * c:7.1f}" for c in idx.position) if idx.tracked else "not tracked"
        q = frame.hand.orientation
        orient = " ".join(f"{c:6.3f}" for c in q) if q else "not yet"
        print(f"index mm: {pos}   hand orientation (w x y z): {orient}")
