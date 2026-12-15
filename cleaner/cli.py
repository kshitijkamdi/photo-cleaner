import argparse
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import cv2

from . import movement
from .config import Settings, OUTPUTS
from .database import database
from .progress import Display
from .scan import PLAN_VERSION, scan
from .scanner import SKIP, checked


def validate_root(directory):
    root = Path(os.path.abspath(directory))
    for part in [*reversed(root.parents), root]:
        checked(part, True)
    root = root.resolve(strict=True)
    if any(part.casefold() in SKIP for part in root.parts):
        raise ValueError("Choose the original folder outside output and application directories.")
    with os.scandir(root) as entries:
        next(entries, None)
    return root


def prompt_root():
    print("\nOffline Photo Cleaner\nPaste a folder path to scan   |   UNDO to restore   |   Q to quit\n")
    undo = False
    while True:
        prompt = "Original photo folder" if undo else "Photo folder"
        value = input(f"{prompt}: ").strip()
        if value.casefold() == "q":
            return None, undo
        if value.casefold() == "undo":
            undo = True
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        try:
            path = Path(value)
            if not path.is_absolute():
                raise ValueError(r"Enter a full path such as C:\Users\User\Downloads\Kerala Photos")
            return validate_root(path), undo
        except (OSError, ValueError) as exc:
            print("Invalid folder.", exc)


def confirm(question, report=None):
    if report:
        print()
    while True:
        hint = "   R for report path" if report else ""
        answer = input(f"{question} [Y/N]{hint} > ").strip().casefold()
        if report and answer == "r":
            print(report)
            continue
        if answer in ("y", "yes", "n", "no"):
            return answer in ("y", "yes")
        print("Please enter Y or N.")


def show_destinations(root, counts):
    for decision, folder in OUTPUTS.items():
        if counts[decision]:
            print(f"{counts[decision]:,} {decision} -> {root / folder}")


def execute_moves(db, root, undo):
    movement.recover(db, root)
    action = movement.undo if undo else movement.apply
    success = skipped = 0
    if undo:
        total = db.execute("SELECT count(*) FROM moves WHERE status='moved'").fetchone()[0]
    else:
        total = sum(1 for _ in movement.candidates(db, root))
    phase = "Restoring files" if undo else "Moving files"
    with Display(phase, total).running() as display:
        for ok in action(db, root, display.activity):
            success += ok
            skipped += not ok
            display.advance(failed=not ok)
    if display.live:
        verb = "Restored" if undo else "Moved"
        print(f"\n{verb} {success:,}   |   Skipped {skipped:,}")
    else:
        label = "Undo summary" if undo else "Move summary"
        print(f"{label}   Successful {success:,}   Skipped {skipped:,}")
    if skipped > 3:
        print("Showing the first three skips. See the moves table in history.sqlite for all reasons.")
    return 1 if skipped else 0


def interactive():
    root, undo = prompt_root()
    if root is None:
        return 0
    with database(root) as (db, folder):
        if undo:
            if not db.execute("SELECT 1 FROM moves WHERE status IN ('moving','restoring','moved')").fetchone():
                print("No outstanding moves for this folder.")
                return 0
            question = "Restore all moved photos to this folder?"
        else:
            progress = scan(db, root, folder, Settings(), False)
            total = sum(progress.count[key] for key in OUTPUTS)
            if not total:
                print("No photos to move.")
                return 0
            question = f"Move {total:,} {'photo' if total == 1 else 'photos'}?"
        if not confirm(question, None if undo else folder / "report.csv"):
            print("No files moved.")
            return 0
        return execute_moves(db, root, undo)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run without arguments for interactive mode. Use python -m cleaner setup for YuNet.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--mode", choices=["scan", "apply", "undo"], default="scan")
    parser.add_argument("--fresh", action="store_true", help="Discard cached classifications")
    for name, default in vars(Settings()).items():
        parser.add_argument("--" + name, type=type(default), default=default)
    if argv is None:
        argv = sys.argv[1:]
    try:
        if not argv:
            return interactive()
        args = parser.parse_args(argv)
        root = validate_root(args.directory)
        with database(root) as (db, folder):
            if args.mode == "scan":
                config = Settings(**{k: getattr(args, k) for k in vars(Settings())})
                config.validate()
                scan(db, root, folder, config, args.fresh)
                print(folder / "report.csv")
                return 0
            if args.mode == "apply":
                if not db.execute("SELECT 1 FROM settings WHERE complete=1 AND config LIKE ?",
                                  (PLAN_VERSION + "%",)).fetchone():
                    raise ValueError("Complete a scan first")
                pending = Counter(row["decision"] for row in movement.candidates(db, root))
                show_destinations(root, pending)
            else:
                print("Undo restores all outstanding moves for this directory.")
            token = args.mode.upper()
            if input(f"Type {token} to reconcile interruptions and {args.mode} in {root}: ") != token:
                print("Cancelled")
                return 1
            return execute_moves(db, root, args.mode == "undo")
    except EOFError:
        print("Input closed. Cancelled.")
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Re-run to resume.")
        return 130
    except (OSError, ValueError, sqlite3.Error, cv2.error) as exc:
        print("Error", exc)
        return 1
