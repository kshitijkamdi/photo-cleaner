# Offline Photo Cleaner

Windows CLI for reviewing screenshots and photos where YuNet detects zero faces. Scan is the default. **Inspect the CSV and keep a backup before applying.** Face detection can miss people, especially in group shots, profiles, poor lighting and blurry images. Moving files to review frees **zero bytes**. There is no delete command.

## Start an interactive session

After setup, double-click **start.bat** in the project folder. It uses the project's virtual environment and waits for a key before closing. In PowerShell from this folder, run either of these commands depending on your environment.

```powershell
.\.venv\Scripts\python.exe -m cleaner
# With the virtual environment already activated
python -m cleaner
```

1. Paste the **absolute folder path** at the first prompt. Windows File Explorer's **Copy as path** works with quotes, spaces and Unicode characters. Type **Q** to exit.
2. Scanning starts immediately. The summary shows face and screenshot counts, then the number of photos staying in place or going to each folder. At the move prompt, type **R** to display the full CSV path without moving files. Terminals with hyperlink support also let you open **report.csv** from the summary. A screenshot with zero detected faces counts once in the review total. Processing errors stay in place.
3. Type **Y** to approve all displayed destinations or **N** to leave everything in place. Confirmed moves create folders as needed inside the selected root. Review candidates go to `Review_for_Deletion`. Uncertain images go to `uncertain`, even when no face was detected. For example, `Trips\Screenshot_01.png` classified as uncertain moves to `uncertain\Trips\Screenshot_01.png`. Inspect these images separately. Their size is excluded from potential storage savings. Both output names are reserved and skipped at all depths. Existing files are never overwritten.
4. To restore files, launch again and type **UNDO** at the first prompt. Enter the same original folder path and confirm with **Y**. This restores all outstanding moves for that folder across runs, without scanning again.

Press **Ctrl+C** to interrupt. Relaunch with the same folder to resume a scan. Already completed moves remain in the journal and can be undone. If a scan finds no remaining candidates after an interrupted move, use **UNDO** to reconcile and restore outstanding moves.

## Live progress

Existing installations need one dependency update. From the project folder run

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Rich refreshes the active display four times per second in supported PowerShell and Command Prompt terminals. The spinner shows activity even while one large image is being processed. Each completed progress bar stays visible with its final count.

* **Directory discovery** shows a pulsing bar and running image count. The total becomes known when discovery finishes.
* **Scanning images** shows processed and total files, percentage, elapsed time, speed, ETA, detection counts, errors and potential review size. Each active worker reports its current stage and relative path. Short stages may finish between refreshes.
* **Moving files** and **Restoring files** each have a separate bar. Processed counts include attempts that were safely skipped. Successful and skipped counts are shown separately.

The scan bar advances after SQLite saves a result. Cached results count toward completion. Speed is the average for new work in the current phase. ETA appears after two new results and may fluctuate as file sizes vary. The spinner can continue during CSV export after image processing reaches 100%.

Redirected output and unsupported terminals use plain text with phase boundaries and periodic updates as work completes. To force this mode, set `$env:CLEANER_PLAIN = "1"` in PowerShell or `set CLEANER_PLAIN=1` in Command Prompt before launching. Clear the variable or open a new shell to restore automatic detection.

## Install once in PowerShell

Use 64-bit Python 3.13 and run from the project directory. The explicit virtual environment interpreter works without activating scripts.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m cleaner setup
& $py -m pytest tests -q
```

Setup downloads the [OpenCV Zoo YuNet March 2023 model](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) into `models`, checks its [published SHA-256](https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx) and runs CPU inference. The model uses the [MIT license](models/LICENSE). Valid local weights are reused. After installation all three modes work offline. For an offline transfer, copy the verified ONNX file to the same relative path on a machine with the dependencies installed.

## Try four synthetic files

Run these in one PowerShell session. Each invocation of the sample generator creates a new folder.

```powershell
$py = ".\.venv\Scripts\python.exe"
$sample = & $py make_sample.py
& $py -m cleaner "$sample"
& $py -m cleaner "$sample" --mode apply
& $py -m cleaner "$sample" --mode undo
```

Open the printed report before applying. Type `APPLY` at the first confirmation and `UNDO` at the second. Expect two review files, one uncertain file and three restores. The intentionally corrupt JPEG stays in place.

## Advanced command-line modes

Replace the example path with a folder of backed-up copies. Run one command at a time. After upgrading, scan once before applying so the report includes uncertain destinations. Existing undo history remains available.

```powershell
$py = ".\.venv\Scripts\python.exe"
$folder = "D:\Photo Test"
& $py -m cleaner "$folder" --mode scan
& $py -m cleaner "$folder" --mode apply
& $py -m cleaner "$folder" --mode undo
```

* Scan recursively reads JPG, JPEG, PNG, WebP, BMP, TIFF and TIF. It skips links, junctions, other reparse points, review directories, project caches and the state directory. Keep your state directory outside the selected folder.
* The latest `report.csv` and `history.sqlite` are under `%LOCALAPPDATA%\Photo-Cleaner-State\<root hash>`. Keep this directory private and backed up. Undo relies on it and the original absolute folder path. Each scan replaces the previous CSV. Editing the CSV does not change the plan.
* Apply uses the last completed scan. It moves each verified candidate once, for example from `Trips\a.jpg` to `Review_for_Deletion\Trips\a.jpg` within the selected root. Existing names and changed files are skipped and logged. Review bytes are the sum of candidate file lengths. Overlapping categories count once.
* Undo attempts **all outstanding moves for this root**, including earlier runs. It leaves empty directories. Scan again before another apply.
* Choose one common parent for one review folder, or use separate non-overlapping roots with independent histories. Avoid simultaneous editing, syncing or renaming. Use local storage.

## Scan options

| Option | Default | Meaning |
|---|---:|---|
| `--workers` | 1 | 1 to 4 concurrent images. Keep 1 on a 4 GB machine. |
| `--score` | 0.75 | Minimum detection confidence. Lower values may catch more faces and more false positives. |
| `--nms` | 0.3 | Overlap threshold for suppressing repeated detections. Both thresholds accept values above 0 through 1. |
| `--initial` | 640 | First pass long edge cap in pixels, minimum 128. |
| `--retry` | 1280 | Second pass long edge after zero faces, above initial and at most 4096. |
| `--megapixels` | 32 | Maximum input pixels in millions, 1 to 80. Higher limits increase memory use. |
| `--fresh` | off | Reprocess everything, retaining move history. |

## Troubleshooting

- **Interrupted scan** — Repeat the same scan command. Discovery restarts and completed classifications are reused. Config changes invalidate the cache. Use `--fresh` after edits that preserve timestamps and size.
- **Interrupted move** — Repeat apply or undo with confirmation. The journal is reconciled first. If neither path verifies, preserve both locations and inspect the history and backups before making changes.
- **Collision or changed file** — Keep both versions. Resolve conflicts manually and retry. A changed review file cannot be restored automatically. Scan again with `--fresh` to reassess changed originals.
- **Database locked or access denied** — Close competing instances or open CSV files. Check permissions and available space. Repeat the scan if export failed.
- **Model error** — Run setup again with internet access and check pinned dependencies with `& $py -m pip check`. A checksum mismatch blocks inference.
- **Errors and uncertainty** — Inspect CSV reasons. Oversized, multi-frame and very small images are left untouched. Some damaged images can still decode. Screenshot heuristics can miss renamed captures or misclassify edits. Inspect review files manually.
- **Memory pressure** — Use `--workers 1 --megapixels 16 --initial 512 --retry 960`. Large decoded images can consume much more RAM than their disk size.

See [TRD.md](TRD.md) for the implementation and verification limits.
