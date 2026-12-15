import os

import cv2
import numpy as np
from PIL import Image, ImageOps

from .scanner import checked, digest, signature


def load(path, stamp, config, activity=lambda stage: None):
    if signature(checked(path)) != stamp:
        raise OSError("Changed before processing")
    with path.open("rb") as stream:
        checksum = digest(stream)
        activity("Reading metadata")
        stream.seek(0)
        with Image.open(stream, formats=["JPEG", "PNG", "WEBP", "BMP", "TIFF"]) as image:
            if image.width * image.height > config.megapixels * 1_000_000:
                raise ValueError("Image exceeds pixel budget")
            if getattr(image, "n_frames", 1) != 1 or min(image.size) < 32:
                raise ValueError("Multi-frame or very small image")
            dimensions = image.size
            exif = image.getexif()
            metadata = " ".join(str(image.info.get(k, ""))[:256]
                                for k in ("Software", "Description", "Comment", "Title"))
            metadata += f" {exif.get(305, '')} {exif.get(270, '')}"
            camera = bool(exif.get(271) or exif.get(272))
            activity("Decoding and orienting image")
            image.draft("RGB", (config.retry, config.retry))
            image.thumbnail((config.retry, config.retry))
            ImageOps.exif_transpose(image, in_place=True)
            frame = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
        if signature(os.fstat(stream.fileno())) != stamp or signature(checked(path)) != stamp:
            raise OSError("Changed while processing")
    return checksum, frame, dimensions, metadata, camera


def resize(frame, edge):
    scale = edge / max(frame.shape[:2])
    size = tuple(max(1, round(x * scale)) for x in frame.shape[1::-1])
    return cv2.resize(frame, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
