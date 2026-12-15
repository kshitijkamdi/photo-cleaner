import re
import cv2
import numpy as np

PATTERN = re.compile(r"screen[ _-]?(shot|capture|grab|recording)|snipping[ _-]?tool|snip & sketch|截屏|截图", re.I)


def assess(name, dimensions, metadata, camera, frame):
    signals = []
    named = bool(PATTERN.search(name))
    tagged = bool(PATTERN.search(metadata))
    if named:
        signals.append("capture filename")
    if tagged:
        signals.append("capture metadata")
    short, long = sorted(dimensions)
    screen = short in {720, 768, 800, 900, 1080, 1200, 1440, 2160} and 1.55 <= long / short <= 2.4
    if screen:
        signals.append("screen proportions")
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    diff = np.abs(np.diff(gray.astype(np.int16), axis=1))
    flat = diff.size > 0 and (diff == 0).mean() > .65 and (diff > 40).mean() > .005
    if flat:
        signals.append("flat regions and sharp edges")
    if camera:
        signals.append("camera EXIF")
    if not camera and (tagged or (named and (screen or flat))):
        result = "yes"
    elif named or tagged or (screen and flat and not camera):
        result = "uncertain"
    else:
        result = "no"
    return result, ", ".join(signals) or "no screenshot signals"
