from dataclasses import dataclass
from pathlib import Path

REVIEW = "Review_for_Deletion"
UNCERTAIN = "uncertain"
OUTPUTS = {"review": REVIEW, "uncertain": UNCERTAIN}
MODEL = Path(__file__).resolve().parents[1] / "models" / "face_detection_yunet_2023mar.onnx"
SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


@dataclass(frozen=True)
class Settings:
    score: float = 0.75
    nms: float = 0.3
    initial: int = 640
    retry: int = 1280
    workers: int = 1
    megapixels: int = 32

    def validate(self):
        if not (0 < self.score <= 1 and 0 < self.nms <= 1):
            raise ValueError("Thresholds must be above zero and at most 1")
        if not (128 <= self.initial < self.retry <= 4096):
            raise ValueError("Require 128 <= initial < retry <= 4096")
        if not (1 <= self.workers <= 4 and 1 <= self.megapixels <= 80):
            raise ValueError("Use 1–4 workers and 1–80 megapixels")
