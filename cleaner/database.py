import hashlib
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def database(root):
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Photo-Cleaner-State"
    key = hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()
    folder = base / key
    folder.mkdir(parents=True, exist_ok=True)
    lock = sqlite3.connect(folder / "lock.sqlite", timeout=0)
    try:
        lock.execute("BEGIN EXCLUSIVE")
        db = sqlite3.connect(folder / "history.sqlite")
        try:
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE IF NOT EXISTS scan(
                    rel TEXT PRIMARY KEY, stamp TEXT, bytes INTEGER, seen INTEGER,
                    decision TEXT, screenshot TEXT, faces INTEGER, reason TEXT, sha256 TEXT);
                CREATE TABLE IF NOT EXISTS issues(path TEXT, reason TEXT);
                CREATE TABLE IF NOT EXISTS moves(
                    id INTEGER PRIMARY KEY, original TEXT, destination TEXT, stamp TEXT,
                    sha256 TEXT, status TEXT, note TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS by_original ON moves(original, status);
                CREATE TABLE IF NOT EXISTS settings(config TEXT, complete INTEGER);
            """)
            yield db, folder
        finally:
            db.close()
    finally:
        lock.close()
