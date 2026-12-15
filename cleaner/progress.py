import math
import os
import threading
import time
from collections import Counter
from contextlib import contextmanager

from rich.console import Console, Group
from rich.live import Live
from rich.progress_bar import ProgressBar
from rich.spinner import Spinner
from rich.text import Text


def storage(size):
    for unit in ("bytes", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            break
        size /= 1024
    return f"{size:,.2f} {unit}"


def duration(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


class Display:
    """Rich reads snapshots on its refresh thread. Workers only publish activity."""

    def __init__(self, phase, total=None, stats=None):
        self.phase, self.total, self.stats = phase, total, stats
        self.cached = stats.cached if stats else 0
        self.done = self.cached
        self.errors = 0
        self.active = {}
        self.lock = threading.Lock()
        self.console = Console()
        self.live = (self.console.is_terminal and not self.console.is_dumb_terminal
                     and not os.environ.get("CLEANER_PLAIN"))
        self.start = self.last = time.monotonic()
        self.elapsed = None
        self.spinner = Spinner("line", style="bold cyan")

    def activity(self, path, stage):
        with self.lock:
            self.active[threading.get_ident()] = (str(path), stage)

    def clear(self):
        with self.lock:
            self.active.pop(threading.get_ident(), None)

    def advance(self, failed=False):
        self.errors += int(failed)
        self.done += 1
        if not self.live and time.monotonic() - self.last >= 15:
            self.last = time.monotonic()
            self.plain()

    def lines(self):
        elapsed = self.elapsed if self.elapsed is not None else time.monotonic() - self.start
        done = self.done
        fresh = done - self.cached
        speed = fresh / elapsed if elapsed > 0 else 0
        timing = f"Elapsed {duration(elapsed)}"
        if self.total is None:
            yield f"{self.phase}   {done:,} images found   Errors {self.errors}"
        else:
            pct = min(99.9, 100 * done / self.total) if done < self.total else 100
            yield f"{self.phase}   {done:,}/{self.total:,} processed   {pct:.1f}%"
            eta = "--"
            if done == self.total:
                eta = "00:00:00"
            elif fresh >= 2 and speed:
                eta = duration(math.ceil((self.total - done) / speed))
            rate = f"{speed:.2f}" if fresh else "--"
            timing += f"   {rate} images/s   ETA {eta}"
        yield timing
        if self.stats:
            c = self.stats.count
            yield (f"Screenshots {c['screenshots']:,}   No faces {c['no_faces']:,}   "
                   f"Review {c['review']:,}   Errors {c['errors']:,}")
            yield f"Potential {storage(c['bytes'])}   cached={self.cached}"
        elif self.total is not None:
            yield f"Successful {done - self.errors:,}   Skipped {self.errors:,}"
        with self.lock:
            active = list(self.active.values())
        for path, stage in active:
            yield f"{stage}   {path}"

    def render(self):
        title, *details = self.lines()
        heading = self.spinner.render(self.console.get_time())
        heading.append("  " + title, style="bold cyan")
        bar = ProgressBar(total=self.total, completed=self.done, pulse=self.total is None,
                          complete_style="cyan", finished_style="green")
        return Group(heading, bar, *(Text(line) for line in details))

    def plain(self):
        print(" | ".join(self.lines()), flush=True)

    @contextmanager
    def running(self):
        self.start = self.last = time.monotonic()
        try:
            if self.live:
                with Live(console=self.console, get_renderable=self.render,
                          refresh_per_second=4, transient=True):
                    yield self
            else:
                self.plain()
                yield self
        finally:
            self.elapsed = time.monotonic() - self.start
            self.active.clear()
            self.plain()


class Progress:
    def __init__(self, db):
        self.total = db.execute("SELECT count(*) FROM scan").fetchone()[0]
        self.count = Counter()
        self.count["errors"] = db.execute("SELECT count(*) FROM issues").fetchone()[0]
        for row in db.execute("SELECT * FROM scan WHERE decision IS NOT NULL"):
            self.add(row["decision"], row["screenshot"], row["faces"], row["bytes"])
        self.cached = self.count["processed"]

    def add(self, decision, shot, faces, size):
        c = self.count
        c["processed"] += 1
        c["screenshots"] += shot == "yes"
        c["no_faces"] += faces == 0
        c["overlap"] += shot == "yes" and faces == 0
        c["with_faces"] += bool(faces)
        c["errors"] += decision == "error"
        c["uncertain"] += decision == "uncertain"
        if decision == "review":
            c["review"] += 1
            c["bytes"] += size

    def summary(self):
        c = self.count
        print("\nScan summary")
        print(f"Total photographs: {self.total:,}")
        print(f"Screenshots: {c['screenshots']:,}")
        print(f"No faces detected: {c['no_faces']:,}")
        print(f"With faces detected: {c['with_faces']:,}")
        print(f"Both screenshot and no faces: {c['overlap']:,}")
        print(f"Unique review candidates: {c['review']:,}")
        print(f"Retained if applied: {self.total - c['review']:,} (includes uncertain and failed images)")
        print(f"Uncertain: {c['uncertain']:,}")
        print(f"Processing errors (including access errors): {c['errors']:,}")
        print(f"Potentially recoverable storage: {storage(c['bytes'])}")
        print("Moving files frees 0 bytes. No photos will be deleted.")
