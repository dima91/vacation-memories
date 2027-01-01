# The working folder

`render_report.json` describes the rendering and the checks of the final file; a `--preview` writes
`render_report_preview.json` instead, so it never overwrites it.

A full run or `--dry-run` over an existing plan first copies it into `WORK_DIR/plan_history/` (the last 30 copies) and
keeps its `excluded` moments out of the new plan.

After every analysis (`--analyze-only`, `--dry-run`, a full run) the pipeline also writes
`WORK_DIR/candidates.json`: the media files with the size and `mtime` they had, and every candidate with its
scores, AI fields, day, group of near duplicates and, when it was left out, the reason. Paths are relative to the
input folder.

The working folder has private permissions (`0700`): it holds thumbnails and metadata of private photos. The cache
(`cache.sqlite3`) and the segments (`segments/`) can be deleted once the video is done; they only make later runs
faster. After a successful export only the segments of that video and of the last preview are kept, so going back to
an earlier cut or resolution encodes its segments again.

Keep the working folder on a local disk: the cache is an SQLite database in WAL mode, which is not reliable on a network
share (NFS, SMB).
