# Tarsio Python SDK

Read live hand tracking from a Tarsio device in a few lines of Python: where each fingertip is, how it is turned, how the
whole hand is turned in the room, and a status for every finger that tells you when to trust it. The SDK can also
re-zero the hand, record to a file, and put the device to sleep.

- **Pure Python 3.9+**, one dependency (`pyserial`). Windows, macOS and Linux.
- **Nothing to set up** — every pose is computed on the tracker module at 238 frames per second; the SDK reads the results over
  USB-C.

## Install

```bash
python3 -m venv ~/tarsio-env
~/tarsio-env/bin/pip install tarsio-sdk
~/tarsio-env/bin/tarsio info          # lists the plugged-in device
```

The package is `tarsio-sdk`; your code imports it as `tarsio` (`pip install tarsio` is an unrelated project). On
Windows use `py -m venv` and `$HOME\tarsio-env\Scripts\…`; on Ubuntu run
`sudo apt install python3-venv && sudo usermod -aG dialout $USER` once (then log out and back in).

## A first script

Fit the device, plug it in, and run:

```python
import tarsio

with tarsio.connect() as hand:                 # finds the device on USB and starts streaming
    for frame in hand.frames(seconds=5):
        index = frame["index"]
        if index.tracked:
            print("index fingertip (mm):", [round(1000 * c, 1) for c in index.position])
```

You should see a line per frame like `index fingertip (mm): [9.8, -101.3, -31.2]`.

## Where next

- **[Coordinate frames](coordinate-frames.md)** — the hand, fingertip and world frames, and the Tarsio Studio
  yaw/pitch/roll conversion.
- **[File format](file-format.md)** — the columns and layout of recorded files.
- **[Glossary](glossary.md)** — plain-language definitions (quaternion, IMU, hand frame, re-zero, …).
- **[API reference](api.md)** — every class and function, from the docstrings.

The full quickstart — reading frames, per-finger status, re-zeroing, recording, and using two hands at once — is in the
project [README](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md).
