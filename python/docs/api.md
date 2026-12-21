# API reference

Generated from the source docstrings. The top-level `tarsio` names are what you use most; the modules below have the
rest.

## Connecting

::: tarsio.connect

::: tarsio.connect_both

::: tarsio.find_ports

## Hand

::: tarsio.Hand

::: tarsio.HandPair

::: tarsio.PairFrame

## Frames and fingers

::: tarsio.Frame

::: tarsio.Finger

::: tarsio.HandOrientation

::: tarsio.Accuracy

::: tarsio.SubscriptionConfig

## Coordinate helpers

::: tarsio.transforms

## Joint angles

::: tarsio.skeleton

## Recording and files

Recording to a file is done with `Hand.record` / `Hand.start_recording` (above, under [Hand](#hand)), or `HandPair`'s
versions for two hands. The functions below cover saving, reading and the multi-hand helpers.

::: tarsio.save

::: tarsio.read

::: tarsio.read_combined

::: tarsio.start_recording

::: tarsio.FrameFile

::: tarsio.CombinedFile

## Errors

::: tarsio.HandError

::: tarsio.HandNotFound

::: tarsio.RezeroError

::: tarsio.RecordingError
