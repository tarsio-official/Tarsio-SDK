# File format

The layout of the files `hand.record` / `tarsio.save` write and `tarsio.read` reads back. The
[README](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#recording-to-a-file) covers how to record and read; this is the full column reference.

## Formats and the description sidecar

A recording's format follows the file's suffix (or pass `format=`):

| Suffix | Format |
|---|---|
| `.csv` | comma-separated values — one header row, then one frame per row |
| `.tsv`, `.txt` | tab-separated values — the same, tabs instead of commas |
| `.jsonl` | JSON Lines — one JSON object per line, nested like `frame.to_dict()` |

Beside every file the SDK writes a description, `session.csv.meta.json`: the device (`serial`, `hand`, `firmware`, and `accuracy`, each fingertip's accuracy measured at its calibration, when the
device has the figures), when
the session started (clock time and Unix time), the frame count and duration, the conventions, and every column with its
unit and meaning. `tarsio.read(path)` returns a `FrameFile` whose `.meta` is this description and whose frames are the
same `Frame` objects the device gives.

Other programs read the data file directly:

```python
import pandas as pd
pd.read_csv("session.csv")
pd.read_csv("session.tsv", sep="\t")
pd.read_json("session.jsonl", lines=True)
```

```matlab
readtable("session.csv")   % MATLAB
```

## Columns (CSV / TSV)

A CSV or TSV file has one header row of column names, then one frame per row. The fingers are `thumb`, `index`,
`middle`, `ring` and `pinky`.

| Column | Unit | Meaning |
|---|---|---|
| `time_s` | s | time since the session started, by the device's clock |
| `unix_time` | s | the frame's time as Unix time: the session's start by the computer's clock, plus `time_s` |
| `counter`, `device_time_us`, `valid`, `dropped_before`, `button_held`, `button_presses` | | as in [What a frame holds](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#what-a-frame-holds) |
| `hand_qw`, `hand_qx`, `hand_qy`, `hand_qz`, `hand_still` | | the hand's orientation (empty until the device has it) and its still flag |
| `<finger>_tracked` | 0/1 | the finger has a pose in this frame |
| `<finger>_x_m`, `<finger>_y_m`, `<finger>_z_m` | m | the fingertip's position in the hand frame |
| `<finger>_qw`, `<finger>_qx`, `<finger>_qy`, `<finger>_qz` | | the fingertip's orientation (fingertip frame → hand frame) |
| `<finger>_calibrated`, `_signal`, `_fused`, `_metal`, `_held`, `_no_imu` | 0/1 | the finger's status: see [Per-finger status](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#per-finger-status) |
| `hand_zeroed_q*`, `<finger>_zeroed_x_m`…, `<finger>_zeroed_q*` | | relative to the re-zero (only with `zeroed`) |
| `<finger>_abd_deg`, `_mcp_deg`, `_pip_deg`, `_dip_deg` (the thumb: `_abd`, `_cmc`, `_mcp`, `_ip`) | deg | joint angles: only in files Tarsio Studio exports |
| `<finger>_mcp_x_m`…, `_pip_…`, `_dip_…`, `_tip_…` (the thumb: `_cmc`, `_mcp`, `_ip`, `_tip`) | m | joint positions, the same: each joint and the fingertip in the hand frame |

## Notes

- **Flags** are written as 0 or 1.
- **Empty cells** mean the frame has no value there: an untracked finger's position and orientation are left empty rather
  than repeating an old pose. (Read back with `tarsio.read`, these become `None`.)
- **Precision:** positions are written to 1 µm, quaternions to six decimals.
- **Excel and decimal commas:** in some locales Excel reads these numbers as text or dates. If that happens, import the
  file with a locale that uses a decimal point.

## The combined two-hand file

`HandPair.record(..., combined=True)` writes a single JSON Lines file for both hands, one synchronized timestep per
line: `{"time_s", "unix_time", "skew_s", "left": {…}, "right": {…}}`, where each side is nested like a single-hand JSON
Lines line (or `null`). Read it with `tarsio.read_combined(path)`. See [Two hands](https://github.com/tarsio-official/Tarsio-SDK/blob/main/python/README.md#two-hands).
