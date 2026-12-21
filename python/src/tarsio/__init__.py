"""tarsio: stream the Tarsio device's finger poses and hand orientation, re-zero the hand, idle the device.

    import tarsio

    with tarsio.connect() as hand:                # finds the device on USB and starts streaming
        print(hand.info)                         # serial, firmware, hand ("right" / "left")
        for frame in hand.frames(seconds=5):     # every frame, as it arrives
            index = frame["index"]
            if index.tracked:
                print(index.position, index.quaternion)
            print(frame.hand.orientation)        # the whole hand's orientation in the room
        hand.rezero()                            # hold the hand flat and still for ~1.5 s
        print(hand.accuracy())                   # each fingertip's accuracy, measured at its calibration
        hand.idle()                              # sleep until hand.wake()

Save frames for other programs: hand.record("session.csv", seconds=10) (or .tsv, .txt, .jsonl), or
hand.start_recording("session.csv") ... hand.stop_recording() for as long as you like (both hands at once:
tarsio.start_recording([left, right], "session.csv")), and read a file back with tarsio.read("session.csv").

Two hands: tarsio.connect(hand="left") and tarsio.connect(hand="right"). See README.md for the frames and units.
"""
from . import skeleton, transforms
from .combined import CombinedFile, read_combined
from .files import FrameFile, Recorder, Recordings, read, save, start_recording
from .hand import Hand, HandError, HandNotFound, RecordingError, RezeroError, connect, find_ports
from .pair import HandPair, PairFrame, connect_both
from .skeleton import JOINT_NAMES, JOINT_ORDER, has_joints, joint_angles, joint_positions, joint_vector
from .sync import ClockSync, sync
from .types import (FINGER_NAMES, FINGER_NUMBERS, Accuracy, Finger, Frame, HandInfo, HandOrientation, SubscriptionConfig,
                    Zero)

__version__ = "0.2.0"
__all__ = ["connect", "find_ports", "Hand", "HandError", "HandNotFound", "RecordingError", "RezeroError", "Frame",
           "Finger", "HandOrientation", "HandInfo", "Zero", "Accuracy", "SubscriptionConfig", "FINGER_NAMES", "FINGER_NUMBERS",
           "transforms", "read", "save", "FrameFile", "Recorder", "Recordings", "start_recording",
           "connect_both", "HandPair", "PairFrame", "sync", "ClockSync", "read_combined", "CombinedFile",
           "skeleton", "joint_angles", "joint_vector", "joint_positions", "has_joints", "JOINT_ORDER", "JOINT_NAMES",
           "__version__"]
