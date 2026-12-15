import csv
from .config import OUTPUTS


def export(db, root, folder):
    report = folder / "report.csv"
    temp = folder / "report.tmp"
    with temp.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["original", "proposed_destination", "bytes", "decision",
                         "screenshot", "faces", "reason", "sha256"])
        for row in db.execute("SELECT * FROM scan"):
            output = OUTPUTS.get(row["decision"])
            dest = root / output / row["rel"] if output else ""
            writer.writerow([root / row["rel"], dest, row["bytes"], row["decision"],
                             row["screenshot"], row["faces"], row["reason"], row["sha256"]])
        for path, reason in db.execute("SELECT * FROM issues"):
            writer.writerow([path, "", "", "error", "", "", "Access error " + reason, ""])
    temp.replace(report)
    return report
