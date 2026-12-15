import io
import time
from unittest.mock import patch

import pytest
from PIL import Image
from rich.console import Console

from cleaner import progress
from cleaner.cli import main
from cleaner.config import REVIEW
from cleaner.progress import Display


def test_timing_uses_only_completed_uncached_work():
    from collections import Counter
    from types import SimpleNamespace

    stats = SimpleNamespace(cached=2, count=Counter(review=1, bytes=2048))
    display = Display("Scanning images", 6, stats)
    display.elapsed = 4
    assert "ETA --" in " ".join(display.lines())
    display.advance()
    assert "ETA --" in " ".join(display.lines())
    display.advance()
    text = " ".join(display.lines())
    assert "4/6 processed" in text and "66.7%" in text
    assert "0.50 images/s" in text and "ETA 00:00:04" in text
    assert "Elapsed 00:00:04" in text and "Potential 2.00 KiB" in text


def test_plain_output_is_bounded(monkeypatch, capsys):
    monkeypatch.setenv("CLEANER_PLAIN", "1")
    with Display("Directory discovery").running() as display:
        assert not display.live
        for _ in range(5000):
            display.advance()
    output = capsys.readouterr().out
    assert len(output.splitlines()) == 2
    assert "5,000 images found" in output
    assert "ETA" not in output and "%" not in output and "\x1b" not in output


def test_live_refresh_without_advancing_and_interrupt(monkeypatch):
    stream = io.StringIO()
    monkeypatch.delenv("CLEANER_PLAIN", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(progress, "Console", lambda: Console(
        file=stream, force_terminal=True, width=96, legacy_windows=False))
    display = Display("Scanning images", 1)
    with pytest.raises(KeyboardInterrupt):
        with display.running():
            display.activity("album/[red]test.png", "Reading metadata")
            time.sleep(0.85)
            raise KeyboardInterrupt
    text = stream.getvalue()
    assert text.count("Reading metadata") >= 2
    assert "[red]test.png" in text and "0/1 processed" in text
    assert "100.0%" not in text
    assert "\x1b[?25h" in text


def test_interactive_progress_phases(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "state"))
    monkeypatch.setenv("CLEANER_PLAIN", "1")
    root = tmp_path / "Photos"
    file = root / "album" / "blue.png"
    file.parent.mkdir(parents=True)
    Image.new("RGB", (240, 180), "blue").save(file)
    stages = []
    original = Display.activity

    def observe(self, path, stage):
        stages.append((self.phase, str(path), stage, self.done))
        original(self, path, stage)

    monkeypatch.setattr(Display, "activity", observe)
    with patch("builtins.input", side_effect=[str(root), "y", "undo", str(root), "y"]):
        assert main([]) == 0
        assert (root / REVIEW / file.relative_to(root)).exists()
        assert main([]) == 0
    assert file.exists()
    output = capsys.readouterr().out
    assert "Directory discovery   1 images found" in output
    for phase in ("Scanning images", "Moving files", "Restoring files"):
        assert f"{phase}   1/1 processed   100.0%" in output
    for stage in ("Reading metadata", "Detecting screenshots", "Detecting human faces"):
        assert ("Scanning images", str(file.relative_to(root)), stage, 0) in stages
    assert "Successful 1   Skipped 0" in output and "Undo summary" in output


def test_rich_interactive_workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "state"))
    monkeypatch.delenv("CLEANER_PLAIN", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    stream = io.StringIO()
    console = Console(file=stream, width=88, force_terminal=True, legacy_windows=False)
    monkeypatch.setattr(progress, "Console", lambda: console)
    root = tmp_path / "Test Photos"
    root.mkdir()
    image = root / "test.png"
    Image.new("RGB", (800, 600), "green").save(image)
    original = image.read_bytes()
    with patch("builtins.input", side_effect=[str(root), "Y", "undo", str(root), "Y"]):
        assert main([]) == 0
        assert (root / REVIEW / image.name).read_bytes() == original
        assert main([]) == 0
    assert image.read_bytes() == original
    text = stream.getvalue()
    for phase in ("Directory discovery", "Scanning images", "Moving files", "Restoring files"):
        assert phase in text
    assert text.count("\x1b[?25h") >= 4
    assert "1/1 processed" in text


def test_completed_bar_stays_visible(monkeypatch):
    stream = io.StringIO()
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.delenv("CLEANER_PLAIN", raising=False)
    monkeypatch.setattr(progress, "Console", lambda: Console(
        file=stream, force_terminal=True, width=80, legacy_windows=False))
    with Display("Scanning images", 1).running() as display:
        display.advance()
    final_frame = stream.getvalue().rsplit("\x1b[2K", 1)[-1]
    assert "100.0%" in final_frame
    assert "ETA" not in final_frame
    assert "━" in final_frame or "─" in final_frame


@pytest.mark.parametrize("width", [44, 80])
def test_compact_summary(tmp_path, width):
    from collections import Counter
    from types import SimpleNamespace

    stream = io.StringIO()
    console = Console(file=stream, width=width, force_terminal=False)
    display = SimpleNamespace(live=True, console=console, elapsed=25.93)
    stats = progress.Progress.__new__(progress.Progress)
    stats.total, stats.cached = 278, 0
    stats.count = Counter(review=165, uncertain=6, with_faces=108, no_faces=170, bytes=16252928)
    stats.summary(display, tmp_path / ("a" * 64) / "report.csv")
    text = stream.getvalue()
    assert REVIEW in text and "uncertain" in text and "107" in text
    assert "15.50 MiB" in text and "10.72 images/s" in text
    assert "report.csv" in text and str(tmp_path) not in text
    assert "cached=0" not in text and "ETA" not in text
