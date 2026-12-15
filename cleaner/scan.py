from concurrent.futures import ThreadPoolExecutor

from .classify import classify
from .faces import Detector
from .progress import Display, Progress
from .report import export
from .scanner import discover

PLAN_VERSION = "v2-"


def scan(db, root, folder, config, fresh):
    detector = Detector(config)
    key = PLAN_VERSION + repr(config)
    with db:
        # The previous version used the same classifier but a different move plan.
        if fresh or not db.execute("SELECT 1 FROM settings WHERE config IN (?,?)",
                                   (key, "v1-" + repr(config))).fetchone():
            db.execute("DELETE FROM scan")
        db.execute("DELETE FROM settings")
        db.execute("INSERT INTO settings VALUES(?,0)", (key,))
        db.execute("DELETE FROM issues")
        db.execute("UPDATE scan SET seen=0")

    def issue(path, exc):
        discovery.errors += 1
        db.execute("INSERT INTO issues VALUES (?,?)", (str(path), str(exc)))

    with Display("Directory discovery").running() as discovery, db:
        for index, (name, stamp, size) in enumerate(discover(root, issue), 1):
            discovery.activity(name, "Indexing")
            changed = db.execute("""
                UPDATE scan SET seen=1 WHERE rel=? AND stamp=? AND decision != 'error'
            """, (name, stamp)).rowcount
            if not changed:
                db.execute("INSERT OR REPLACE INTO scan(rel,stamp,bytes,seen) VALUES(?,?,?,1)",
                           (name, stamp, size))
            discovery.advance()
            if index % 1000 == 0:
                db.commit()
        db.execute("DELETE FROM scan WHERE seen=0")
        discovery.activity("", "Loading saved progress")
        progress = Progress(db)

    def process(row):
        try:
            return classify(root, row, detector, lambda stage: display.activity(row["rel"], stage))
        finally:
            display.clear()

    last = 0
    display = Display("Scanning images", progress.total, progress)
    with display.running(), ThreadPoolExecutor(config.workers) as pool:
        while batch := db.execute("""
            SELECT rowid,* FROM scan WHERE rowid>? AND decision IS NULL ORDER BY rowid LIMIT ?
        """, (last, 2 * config.workers)).fetchall():
            tasks = [pool.submit(process, row) for row in batch]
            for row, task in zip(batch, tasks):
                result = task.result()
                with db:
                    db.execute("""
                        UPDATE scan SET decision=?, screenshot=?, faces=?, reason=?, sha256=? WHERE rel=?
                    """, (*result, row["rel"]))
                last = row["rowid"]
                progress.add(*result[:3], row["bytes"])
                display.advance()
        display.activity("", "Writing CSV report")
        report = export(db, root, folder)
    with db:
        db.execute("UPDATE settings SET complete=1")
    progress.summary(display, report)
    return progress
