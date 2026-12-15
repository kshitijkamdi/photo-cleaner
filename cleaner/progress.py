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
from rich.table import Table
from rich.text import Text

from .config import OUTPUTS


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
        self.finished = False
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
            cached = f"   Cached {self.cached:,}" if self.cached else ""
            yield f"Uncertain {c['uncertain']:,}   Potential {storage(c['bytes'])}{cached}"
        elif self.total is not None:
            yield f"Successful {done - self.errors:,}   Skipped {self.errors:,}"
        with self.lock:
            active = list(self.active.values())
        for path, stage in active:
            yield f"{stage}   {path}"

    def render(self):
        title, *details = self.lines()
        if self.finished:
            total = self.done if self.total is None else self.total
            return Group(Text(title, style="bold green"),
                         ProgressBar(total=total, completed=self.done, finished_style="green"))
        heading = self.spinner.render(self.console.get_time())
        heading.append("  " + title, style="bold cyan")
        bar = ProgressBar(total=self.total, completed=self.done, pulse=self.total is None,
                          complete_style="cyan", finished_style="green")
        return Group(heading, bar, *(Text(line, overflow="ellipsis", no_wrap=True) for line in details))

    def plain(self, boundary=False):
        title, *details = self.lines()
        print(title, flush=True)
        if not boundary:
            for line in details:
                print("  " + line, flush=True)

    @contextmanager
    def running(self):
        self.start = self.last = time.monotonic()
        try:
            if self.live:
                with Live(console=self.console, get_renderable=self.render,
                          refresh_per_second=4, transient=False):
                    yield self
                    self.finished = True
            else:
                self.plain(boundary=True)
                yield self
        finally:
            self.elapsed = time.monotonic() - self.start
            self.active.clear()
            if not self.live:
                self.plain(boundary=True)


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

    def summary(self, display, report):
        c = self.count
        retained = self.total - c["review"] - c["uncertain"]
        elapsed = display.elapsed
        timing = duration(elapsed)
        if self.total > self.cached and elapsed:
            timing += f"   {(self.total - self.cached) / elapsed:.2f} images/s"
        if self.cached:
            timing += f"   {self.cached:,} cached" if display.live else f"   cached={self.cached}"
        if not display.live:
            print(f"\nScan summary   {timing}")
            print(f"Total photographs: {self.total:,}")
            print(f"With faces detected: {c['with_faces']:,}   No faces detected: {c['no_faces']:,}")
            print(f"Screenshots: {c['screenshots']:,}   Both screenshot and no faces: {c['overlap']:,}")
            print(f"Processing errors (including access errors): {c['errors']:,}")
            print(f"Unique review candidates: {c['review']:,} -> {OUTPUTS['review']}")
            print(f"Uncertain: {c['uncertain']:,} -> {OUTPUTS['uncertain']}")
            print(f"Retained if applied: {retained:,}")
            print(f"Potentially recoverable storage: {storage(c['bytes'])}")
        else:
            console = display.console
            console.print(f"\nScan complete   {self.total:,} {'photo' if self.total == 1 else 'photos'}", style="bold cyan")
            console.print(timing + "\n", style="dim")
            narrow = console.width < 60
            grid = Table.grid(padding=(0, 2))
            grid.add_column()
            grid.add_column(justify="right", style="bold")
            if not narrow:
                grid.add_column(style="dim")
            grid.add_row("With faces", f"{c['with_faces']:,}")
            grid.add_row("No faces detected", f"{c['no_faces']:,}")
            grid.add_row("Screenshots", f"{c['screenshots']:,}")
            if c["screenshots"]:
                grid.add_row("  Without faces", f"{c['overlap']:,}")
            grid.add_row("Errors", f"{c['errors']:,}", style="yellow" if c["errors"] else None)
            grid.add_row()
            grid.add_row("Keep in place", f"{retained:,}")
            extra = [] if narrow else [f"{storage(c['bytes'])} potential"]
            grid.add_row(OUTPUTS["review"], f"{c['review']:,}", *extra)
            grid.add_row(OUTPUTS["uncertain"], f"{c['uncertain']:,}")
            if narrow:
                grid.add_row("Potential savings", storage(c['bytes']))
            console.print(grid)
            console.print(Text("\nreport.csv", style=f"underline link {report.as_uri()}"))
        print("No deletion. Moving files frees 0 bytes.")
