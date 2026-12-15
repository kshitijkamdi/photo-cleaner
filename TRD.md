# Phase 1 technical requirements and design

## Implementation plan

1. Establish a local Python environment, verify the model and define per-root SQLite state.
2. Stream discovery into the queue, preprocess one image per worker and combine screenshot evidence with face counts.
3. Persist decisions, display progress and export the dry-run CSV.
4. Journal confirmed same-volume moves and inverse moves, then test interruption, changes and collision handling.

## Data flow

`__main__` dispatches setup or the CLI. `config` defines validated settings. `database` acquires an exclusive SQLite lock for the selected root, keyed by the normalized absolute path. Different overlapping roots cannot coordinate. The application trusts its state files and local filesystem.

`scanner` walks depth first with scandir, checks reparse attributes and records identity using lstat. `scan` marks rows unseen, refreshes them by relative path, and removes stale rows after traversal. Discovery failures enter issues. The scan table holds a single current snapshot. A configuration key and completion flag prevent applying partial results. Errors are retried. The rowid cursor fetches at most twice the worker count. Only the coordinator writes SQLite and each result commits separately. Memory scales with worker count, decoded image size and directory depth. SQLite and report disk usage scale with file count.

`preprocess` streams SHA-256, reads EXIF, requests reduced JPEG decoding where available, thumbnails and corrects orientation in memory. It checks identity before and after reading. `faces` uses a detector per thread with OpenCV CPU backend and one internal thread. The March 2023 ONNX file is 232589 bytes with SHA-256 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`. A blank input checks runtime compatibility. Small images may be enlarged for retry. Upscaling cannot recover missing detail.

`screenshots` evaluates capture patterns, software and description tags, camera EXIF, common display sizes and proportions, and grayscale edge statistics. Capture metadata or a capture name corroborated by dimensions or edges gives a positive result absent camera conflicts. Weak or conflicting evidence yields uncertainty. `classify` gives errors and uncertainty precedence, then marks screenshots or zero detections for review. Otherwise it keeps the file. There is no identity inference.

`progress` counts the union of review decisions and separately tracks overlapping evidence. Speed excludes cached work. ETA starts after discovery. `report` writes a UTF-8 CSV through a temporary file. Apply reads SQLite. Per-image errors appear in the report even when scan exits successfully.

## Movement protocol

The v2 plan routes review decisions to `Review_for_Deletion` and uncertain decisions to `uncertain` after a single confirmation. Both preserve the relative path. Errors and keep decisions remain in place. Discovery skips both folder names. Scanning refreshes v1 plans using compatible cached decisions before apply. Undo and recovery validate recorded destinations independently of the current scan.

`movement` records absolute paths, identity, hash, status, notes and creation time. Each intent commits before filesystem changes. The source must still match device, file ID, size, nanosecond modification time and SHA-256. Directory components are checked for links. Windows uses a same-volume rename that fails on collisions. File bytes, embedded metadata and modification time survive. Filesystem access and change times may vary.

Apply transitions from moving to moved or skipped. Undo transitions from moved through restoring to restored, reverting to moved on failure. After interruption a verified target indicates completion. Otherwise a verified source indicates a pending operation that can be retried under the current command. Ambiguous missing or changed files halt recovery. There is no transactional lock against external changes between verification and rename. Keep the tree stable. On non-Windows platforms the fallback creates a hard link before removing the original name. Interruption can leave both names. Windows is the tested platform.

## Verification boundaries

Use the README pytest command after setup. Tests use temporary images and isolated state. Real YuNet runs on synthetic non-face inputs. Controlled detector results exercise positive-face decisions and inference failure. These tests cover the workflow and do not measure detection accuracy on personal photographs. No 100 GB throughput benchmark or 4 GB hardware certification has been performed.
