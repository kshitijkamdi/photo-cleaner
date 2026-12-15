import csv
import os
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

from cleaner import movement, scanner
from cleaner.cli import main
from cleaner.config import REVIEW
from cleaner.faces import Detector


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "state"))
    folder = tmp_path / "photos भारत"
    folder.mkdir()
    return folder


def make(path, **kwargs):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (180, 120), "red").save(path, **kwargs)
    return path


def run(root, mode="scan", answer=None, *options):
    from unittest.mock import patch
    with patch("builtins.input", return_value=mode.upper() if answer is None else answer):
        return main([str(root), "--mode", mode, *options])


def report(root):
    with next(root.parent.rglob("report.csv")).open(encoding="utf-8-sig") as f:
        return {Path(row["original"]).name: row for row in csv.DictReader(f)}


def test_formats_and_dry_run(root):
    for extension in ["JPG", "jpeg", "png", "webp", "bmp", "tiff", "tif"]:
        make(root / "a folder" / ("file." + extension))
    (root / "bad.jpg").write_bytes(b"corrupt")
    make(root / REVIEW / "ignored.png")
    (root / "ignore.txt").touch()
    before = list(root.rglob("*"))
    assert main([str(root), "--workers", "2"]) == 0
    assert list(root.rglob("*")) == before
    rows = report(root)
    assert len(rows) == 8
    assert rows.pop("bad.jpg")["decision"] == "error"
    for row in rows.values():
        assert row["decision"] == "review", row
        assert row["faces"] == "0"


def test_real_workflow(root):
    files = [make(root / name / "same.jpg") for name in ["one", "two"]]
    originals = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in files}
    assert run(root) == 0
    assert run(root, "apply", "no") == 1
    assert not (root / REVIEW).exists()
    for _ in range(2):
        assert run(root, "apply") == 0
    for path in files:
        assert not path.exists()
        assert (root / REVIEW / path.relative_to(root)).read_bytes() == originals[path][0]
    assert run(root) == 0 and not report(root)
    for _ in range(2):
        assert run(root, "undo") == 0
    for path in files:
        assert (path.read_bytes(), path.stat().st_mtime_ns) == originals[path]


def test_conflicts(root):
    file = make(root / "x.bmp")
    assert run(root) == 0
    dest = root / REVIEW / file.name
    dest.parent.mkdir()
    dest.write_bytes(b"existing")
    assert run(root, "apply") == 1
    assert dest.read_bytes() == b"existing" and file.exists()
    dest.rename(root / "other")
    assert run(root, "apply") == 0
    file.write_bytes(b"new")
    assert run(root, "undo") == 1
    assert file.read_bytes() == b"new" and dest.exists()


def test_changed_same_size_and_time(root):
    file = make(root / "x.bmp")
    assert run(root) == 0
    stat = file.stat()
    file.write_bytes(file.read_bytes()[:-1] + b"Z")
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert run(root, "apply") == 1
    assert file.exists()


@pytest.mark.parametrize("mode", ["apply", "undo"])
def test_interruption(root, monkeypatch, mode):
    file = make(root / "x.png")
    assert run(root) == 0
    if mode == "undo":
        assert run(root, "apply") == 0
    real = movement.rename

    def interrupt(*args):
        real(*args)
        raise KeyboardInterrupt

    monkeypatch.setattr(movement, "rename", interrupt)
    assert run(root, mode) == 130
    monkeypatch.setattr(movement, "rename", real)
    assert run(root, mode) == 0
    assert file.exists() == (mode == "undo")
    assert run(root, "undo") == 0 and file.exists()


@pytest.mark.parametrize("faces", [0, 1])
def test_decisions(root, monkeypatch, faces):
    info = PngImagePlugin.PngInfo()
    info.add_text("Software", "Snipping Tool")
    make(root / "tagged.png", pnginfo=info)
    make(root / "photo.jpg")
    make(root / "Screenshot_01.png")
    calls = []

    def detect(self, frame):
        calls.append(max(frame.shape))
        return faces

    monkeypatch.setattr(Detector, "detect", detect)
    assert run(root) == 0
    rows = report(root)
    assert rows["tagged.png"]["decision"] == "review"
    assert rows["tagged.png"]["screenshot"] == "yes"
    assert rows["photo.jpg"]["decision"] == ("keep" if faces else "review")
    assert rows["Screenshot_01.png"]["decision"] == "uncertain"
    assert calls.count(1280) == (0 if faces else 3)
    calls.clear()
    assert run(root) == 0
    assert calls == [128]


def test_failed_inference_and_orientation(root, monkeypatch):
    exif = Image.Exif()
    exif[274] = 6
    make(root / "x.jpg", exif=exif)

    def detect(self, frame):
        if frame.shape[0] != 128:
            assert frame.shape[:2] == (180, 120)
            raise RuntimeError("inference failed")
        return 0

    monkeypatch.setattr(Detector, "detect", detect)
    assert run(root) == 0
    row = report(root)["x.jpg"]
    assert row["decision"] == "error" and "inference failed" in row["reason"]
    assert not row["faces"]


def test_reparse_point():
    from types import SimpleNamespace
    assert scanner.linked(SimpleNamespace(st_mode=0, st_file_attributes=1024))


def test_scan_resume(root, monkeypatch, capsys):
    from cleaner import scan
    make(root / "1.png")
    make(root / "2.png")
    original = scan.classify
    calls = []

    def interrupt(*args):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return original(*args)

    monkeypatch.setattr(scan, "classify", interrupt)
    assert run(root) == 130
    assert run(root, "apply") == 1
    assert run(root) == 0
    assert "cached=1" in capsys.readouterr().out
    assert len(calls) == 3


def test_interrupted_before_rename(root, monkeypatch):
    file = make(root / "hello.png")
    assert run(root) == 0

    def interrupt(*args):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(movement, "rename", interrupt)
        assert run(root, "apply") == 130
    assert file.exists()
    assert run(root, "apply") == 0 and not file.exists()
    assert run(root, "undo") == 0 and file.exists()


def test_screen_size_alone(root):
    Image.new("RGB", (1920, 1080)).save(root / "plain.png")
    Image.new("RGB", (1920, 1080)).save(root / "Screenshot.png")
    assert run(root) == 0
    rows = report(root)
    assert rows["plain.png"]["screenshot"] == "no"
    assert rows["Screenshot.png"]["screenshot"] == "yes"
