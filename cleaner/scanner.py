import os
import stat
import hashlib
from pathlib import Path

from .config import OUTPUTS

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"}
SKIP = {".venv", ".git", "__pycache__", ".pytest_cache", "photo-cleaner-state"}
SKIP.update(name.casefold() for name in OUTPUTS.values())


def linked(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024


def checked(path, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if linked(info) or not expected(info.st_mode):
        raise OSError(f"Unsafe file or directory: {path}")
    return info


def safe_path(root, relative, create=False):
    if relative.anchor or ".." in relative.parts or not relative.parts:
        raise ValueError("Invalid relative path")
    parent = root
    checked(parent, True)
    for part in relative.parts[:-1]:
        parent /= part
        if create:
            parent.mkdir(exist_ok=True)
        checked(parent, True)
    return parent / relative.name


def signature(info):
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}"


def digest(stream):
    stream.seek(0)
    return hashlib.file_digest(stream, "sha256").hexdigest()


def discover(root, error):
    def visit(folder):
        try:
            with os.scandir(folder) as entries:
                for item in entries:
                    path = Path(item.path)
                    try:
                        info = item.stat(follow_symlinks=False)
                        if linked(info):
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            if item.name.casefold() not in SKIP:
                                yield from visit(path)
                        elif stat.S_ISREG(info.st_mode) and path.suffix.lower() in EXTENSIONS:
                            # Windows DirEntry metadata can omit the device and file ID.
                            info = checked(path)
                            yield str(path.relative_to(root)), signature(info), info.st_size
                    except OSError as exc:
                        error(path, exc)
        except OSError as exc:
            error(folder, exc)
    yield from visit(root)
