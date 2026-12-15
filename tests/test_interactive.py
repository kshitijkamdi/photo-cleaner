import csv
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from cleaner.cli import main
from cleaner.config import REVIEW


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "state"))
    folder = tmp_path / "Kerala Photos കേരളം"
    folder.mkdir()
    return folder


def picture(path, size=(160, 120)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "blue").save(path)
    return path.read_bytes()


def session(*answers):
    with patch("builtins.input", side_effect=answers):
        return main([])


def test_retry_and_decline(root, capsys):
    file = root / "Screenshot.png"
    original = picture(file, (1920, 1080))
    (root / "bad.jpg").write_bytes(b"bad")
    assert session("", "relative", str(root / "missing"), str(file),
                   f'  "{root}"  ', "", "maybe", "n") == 0
    output = capsys.readouterr().out
    assert output.count("Invalid folder") == 4
    assert output.count("Please enter Y or N") == 2
    for line in ("Total photographs: 2", "Screenshots: 1", "No faces detected: 1",
                 "Both screenshot and no faces: 1", "Unique review candidates: 1",
                 "Retained if applied: 1", "Processing errors (including access errors): 1",
                 "Potentially recoverable storage", "images/s"):
        assert line in output
    assert file.read_bytes() == original
    assert not (root / REVIEW).exists()


def test_nested_move_reuse_exclusion_and_undo(root, capsys):
    rel = Path("Trip 1") / "Day 2" / "image.png"
    original = picture(root / rel)
    for name in ("Photo-Cleaner-State", ".venv", REVIEW):
        picture(root / "other" / name / "skip.png")
    assert session(f"'{root}'", "Y") == 0
    assert "Total photographs: 1" in capsys.readouterr().out
    assert (root / REVIEW / rel).read_bytes() == original
    assert not (root / rel).exists()
    assert session(str(root / REVIEW / rel.parent), str(root)) == 0
    output = capsys.readouterr().out
    assert "Invalid folder" in output and "Total photographs: 0" in output
    second = picture(root / "second.png")
    assert session(str(root), "y") == 0
    assert (root / REVIEW / "second.png").read_bytes() == second
    assert not (root / REVIEW / REVIEW).exists()
    assert session("undo", str(root), "N") == 0
    assert not (root / rel).exists()
    assert session("UNDO", str(root), "Y") == 0
    assert (root / rel).read_bytes() == original
    assert (root / "second.png").read_bytes() == second


def test_existing_destination(root):
    original = picture(root / "image.png")
    target = root / REVIEW / "image.png"
    target.parent.mkdir()
    target.write_bytes(b"existing")
    assert session(str(root), "Y") == 1
    assert target.read_bytes() == b"existing"
    assert (root / "image.png").read_bytes() == original


def test_report_path_is_optional_and_never_confirms(root, capsys):
    picture(root / "image.png")
    assert session(str(root), "N") == 0
    report = next(root.parent.rglob("report.csv"))
    assert str(report.parent) not in capsys.readouterr().out
    assert session(str(root), "r", "n") == 0
    assert str(report) in capsys.readouterr().out
    assert not (root / REVIEW).exists()


def test_uncertain_only_decline_apply_rescan_undo(root, capsys):
    rel = Path("Trip") / "Screenshot_01.png"
    original = picture(root / rel)
    dest = root / "uncertain" / rel
    assert session(str(root), "N") == 0
    assert not dest.exists() and (root / rel).read_bytes() == original
    with next(root.parent.rglob("report.csv")).open(encoding="utf-8-sig") as stream:
        row = next(csv.DictReader(stream))
    assert row["decision"] == "uncertain"
    assert Path(row["proposed_destination"]) == dest
    assert session(str(root), "Y") == 0
    assert "Retained if applied: 0" in capsys.readouterr().out
    assert not (root / rel).exists() and dest.read_bytes() == original
    assert not (root / REVIEW).exists()
    assert session(str(root / "uncertain"), str(root)) == 0
    output = capsys.readouterr().out
    assert "Invalid folder" in output and "Total photographs: 0" in output
    assert session("undo", str(root), "Y") == 0
    assert (root / rel).read_bytes() == original


def test_mixed_destinations_and_collision(root):
    normal = picture(root / "plain.jpg")
    uncertain = picture(root / "Screenshot_a.png")
    blocked = picture(root / "Screenshot_b.png")
    collision = root / "uncertain" / "Screenshot_b.png"
    collision.parent.mkdir()
    collision.write_bytes(b"existing")
    assert main([str(root)]) == 0
    with patch("builtins.input", return_value="APPLY"):
        assert main([str(root), "--mode", "apply"]) == 1
    assert (root / REVIEW / "plain.jpg").read_bytes() == normal
    assert (root / "uncertain" / "Screenshot_a.png").read_bytes() == uncertain
    assert collision.read_bytes() == b"existing"
    assert (root / "Screenshot_b.png").read_bytes() == blocked
    assert session("undo", str(root), "Y") == 0
    assert (root / "plain.jpg").read_bytes() == normal
    assert (root / "Screenshot_a.png").read_bytes() == uncertain


@pytest.mark.parametrize("stop,code", [(KeyboardInterrupt, 130), (EOFError, 1)])
def test_cancel_at_confirmation(root, stop, code):
    original = picture(root / "photo.jpg")
    assert session(str(root), stop) == code
    assert (root / "photo.jpg").read_bytes() == original
    assert not (root / REVIEW).exists()


def test_module_and_launcher(root):
    project = Path(__file__).resolve().parents[1]
    command = [sys.executable, "-m", "cleaner"]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    original = picture(root / "sample.png")
    result = subprocess.run(command, input=f'"{root}"\nY\n', cwd=project, env=env,
                            capture_output=True, encoding="utf-8", timeout=60, check=True)
    assert "[Y/N]" in result.stdout
    assert (root / REVIEW / "sample.png").read_bytes() == original
    if os.name == "nt":
        command = ["cmd.exe", "/d", "/c", str(project / "start.bat")]
    subprocess.run(command, input=f"undo\n{root}\ny\n\n", cwd=root.parent if os.name == "nt" else project,
                   env=env, encoding="utf-8", timeout=60, check=True)
    assert (root / "sample.png").read_bytes() == original
