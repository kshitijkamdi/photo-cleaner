from pathlib import Path

from . import preprocess, screenshots
from .scanner import safe_path


def classify(root, row, detector, activity=lambda stage: None):
    try:
        path = safe_path(root, Path(row["rel"]))
        cfg = detector.settings
        activity("Checking file integrity")
        checksum, frame, dimensions, metadata, camera = preprocess.load(path, row["stamp"], cfg, activity)
        activity("Detecting screenshots")
        small = preprocess.resize(frame, min(cfg.initial, max(frame.shape[:2])))
        shot, evidence = screenshots.assess(path.stem, dimensions, metadata, camera, small)
        activity("Detecting human faces")
        count = detector.detect(small)
        if not count:
            activity("Retrying face detection at higher resolution")
            count = detector.detect(preprocess.resize(frame, cfg.retry))
        decision = "keep"
        if shot == "uncertain":
            decision = "uncertain"
        elif shot == "yes" or not count:
            decision = "review"
        reason = f"{dimensions[0]}x{dimensions[1]}, {evidence}, faces detected={count}"
        return decision, shot, count, reason, checksum
    except Exception as exc:
        return "error", None, None, f"{type(exc).__name__}: {exc}", None
