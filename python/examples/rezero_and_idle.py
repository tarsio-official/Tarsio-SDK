"""Re-zero with the hand flat, show how far each finger has bent since, then idle the device.
With two devices plugged in it uses the right hand; for the left one:  python rezero_and_idle.py left
"""
import math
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
    input("Lay the hand flat on the table and press Enter ... ")
    zero = hand.rezero()
    print("re-zeroed on:", ", ".join(zero.fingers))

    for frame in hand.frames(seconds=10):
        if frame.counter % 48:
            continue
        bends = []
        for f in frame:
            if f.quaternion_zeroed is not None:
                angle = math.degrees(2 * math.acos(min(1.0, abs(f.quaternion_zeroed[0]))))
                bends.append(f"{f.name} {angle:5.1f} deg")
        print("   ".join(bends))

    hand.idle()            # the device stops measuring; hand.wake() to resume
    print("idle")
