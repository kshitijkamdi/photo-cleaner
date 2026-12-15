import os
from pathlib import Path

from .config import OUTPUTS, REVIEW
from .scanner import checked, digest, safe_path, signature


def verify(path, row):
    if signature(checked(path)) != row["stamp"]:
        raise OSError("File identity, size or modification time changed")
    with path.open("rb") as stream:
        if digest(stream) != row["sha256"]:
            raise OSError("Content changed")
    if signature(checked(path)) != row["stamp"]:
        raise OSError("Changed during verification")


def rename(source, target):
    if os.name == "nt":
        os.rename(source, target)  # Windows refuses existing destinations
    else:
        os.link(source, target, follow_symlinks=False)
        source.unlink()  # same inode remains at target


def record(db, row, status, note="", *, announce=True):
    with db:
        db.execute("UPDATE moves SET status=?, note=? WHERE id=?", (status, note, row["id"]))
    if note and announce:
        print(row["original"], note)


def paths(root, row, reverse):
    rel = Path(row["original"]).relative_to(root)
    if rel.parts[0].casefold() == REVIEW.casefold():
        raise ValueError("Invalid source")
    destination = Path(row["destination"]).relative_to(root)
    if destination not in (Path(folder) / rel for folder in OUTPUTS.values()):
        raise ValueError("Invalid destination")
    return (destination, rel) if reverse else (rel, destination)


def transfer(db, root, row, activity, announce=True):
    reverse = row["status"] == "restoring"
    before, after = ("moved", "restored") if reverse else ("skipped", "moved")
    src, dst = paths(root, row, reverse)
    try:
        activity(src, "Verifying file integrity")
        source = safe_path(root, src)
        verify(source, row)
        target = safe_path(root, dst, create=True)
        if checked(target.parent, True).st_dev != checked(source).st_dev:
            raise OSError("Cross-volume move refused")
        activity(src, "Restoring" if reverse else "Moving")
        rename(source, target)
    except OSError as exc:
        record(db, row, before, str(exc), announce=announce)
        return False
    record(db, row, after)
    return True


def recover(db, root):
    # Reconcile the journal only. A new scan may have changed the decision.
    for row in db.execute("SELECT * FROM moves WHERE status IN ('moving','restoring') ORDER BY id"):
        reverse = row["status"] == "restoring"
        src, dst = paths(root, row, reverse)
        try:
            verify(safe_path(root, dst), row)
        except OSError:
            try:
                verify(safe_path(root, src), row)
            except OSError as exc:
                raise ValueError(f"Cannot verify interrupted move. Inspect {src} and {dst}") from exc
            record(db, row, "moved" if reverse else "skipped", "Interrupted before rename")
        else:
            record(db, row, "restored" if reverse else "moved", "Recovered completed rename")


def candidates(db, root):
    for row in db.execute("SELECT * FROM scan WHERE decision IN ('review','uncertain')"):
        if not db.execute("SELECT 1 FROM moves WHERE original=? AND status='moved'",
                          (str(root / row["rel"]),)).fetchone():
            yield row


def apply(db, root, activity=lambda path, stage: None):
    skipped = 0
    for item in candidates(db, root):
        with db:
            ident = db.execute("""
                INSERT INTO moves(original,destination,stamp,sha256,status) VALUES(?,?,?,?,'moving')
            """, (str(root / item["rel"]), str(root / OUTPUTS[item["decision"]] / item["rel"]),
                  item["stamp"], item["sha256"])).lastrowid
        row = db.execute("SELECT * FROM moves WHERE id=?", (ident,)).fetchone()
        ok = transfer(db, root, row, activity, announce=skipped < 3)
        skipped += not ok
        yield ok


def undo(db, root, activity=lambda path, stage: None):
    skipped = 0
    with db:
        db.execute("UPDATE settings SET complete=0")
    for item in db.execute("SELECT id FROM moves WHERE status='moved' ORDER BY id DESC"):
        with db:
            db.execute("UPDATE moves SET status='restoring' WHERE id=?", (item["id"],))
        row = db.execute("SELECT * FROM moves WHERE id=?", (item["id"],)).fetchone()
        ok = transfer(db, root, row, activity, announce=skipped < 3)
        skipped += not ok
        yield ok
