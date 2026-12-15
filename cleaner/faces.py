import hashlib
import threading
from tempfile import NamedTemporaryFile
from pathlib import Path
from urllib.request import urlopen

import cv2
import numpy as np

from .config import MODEL, SHA, Settings


def verified(data):
    return hashlib.sha256(data).hexdigest() == SHA


def setup():
    if not MODEL.exists() or not verified(MODEL.read_bytes()):
        url = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/"
        with urlopen(url + MODEL.name, timeout=60) as response:
            data = response.read(232590)
        if not verified(data):
            raise ValueError("YuNet download failed SHA-256 verification")
        MODEL.parent.mkdir(exist_ok=True)
        with NamedTemporaryFile(dir=MODEL.parent, suffix=".download", delete=False) as output:
            output.write(data)
        Path(output.name).replace(MODEL)
    Detector(Settings())
    print("Verified YuNet and tested CPU inference", MODEL)


class Detector:
    def __init__(self, settings):
        self.settings = settings
        self.local = threading.local()
        self.data = MODEL.read_bytes() if MODEL.is_file() else b""
        if not verified(self.data):
            raise ValueError("YuNet missing or damaged. Run python -m cleaner setup")
        cv2.setNumThreads(1)
        cv2.ocl.setUseOpenCL(False)
        self.detect(np.zeros((128, 128, 3), np.uint8))

    def detect(self, frame):
        size = frame.shape[1], frame.shape[0]
        if not hasattr(self.local, "net"):
            self.local.net = cv2.FaceDetectorYN.create(
                "onnx", np.frombuffer(self.data, dtype=np.uint8),
                np.empty(0, dtype=np.uint8), size, self.settings.score,
                self.settings.nms, 5000, cv2.dnn.DNN_BACKEND_OPENCV, cv2.dnn.DNN_TARGET_CPU)
        net = self.local.net
        net.setInputSize(size)
        status, faces = net.detect(frame)
        if status != 1:
            raise RuntimeError("YuNet inference failed")
        return 0 if faces is None else len(faces)
