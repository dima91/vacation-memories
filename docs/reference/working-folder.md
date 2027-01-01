# The working folder

Everything the program writes is in the working folder: `WORK_DIR` in `.env`, or `--workdir`. The media folder is only
read.

It has private permissions (`0700`), because most of its files hold something of your photos: thumbnails, file names,
dates, descriptions. Do not publish it, and do not attach its files to a bug report. Keep it on a local disk: the cache is an
SQLite database in WAL mode, which is not reliable on a network share (NFS, SMB).

## Files of a run

| File | What it is | If you delete it |
| --- | --- | --- |
| `memories.mp4`, or the name given with `--output` | the video | you lose it; `--render-only` makes it again |
| `<name>_preview.mp4` | the `--preview` of the video | made again by the next preview |
| `<name>.partial.mp4` | a video that failed the final checks, or is being written | nothing is lost, when no run is active |
| `edit_plan.json` | the [edit plan](edit-plan.md) | you lose your edits; the next run makes a new plan |
| `plan_history/` | copies of the plan, taken before a new one replaces it (the last 30) | you lose the earlier versions |
| `cache.sqlite3` (with `-wal` and `-shm`) | the results of the analysis and the answers of the vision model | the next run analyzes everything again, which can take hours |
| `candidates.json` | every moment found, with scores, AI fields, duplicates and the reason it was left out; the media with their size and date | the editor shows the folder as not analyzed, until a quick run from the cache |
| `segments/` | the clips already encoded, for the next render | the next render encodes them again |
| `render_report.json`, `render_report_preview.json` | the rendering and the checks of the last video, and of the last preview | nothing is lost |
| `run_config.json` | the parameters of the last run, for `--resume` | that run cannot be resumed |
| `run.log` | the log | nothing is lost |
| `status.json` | the state of the run: phase, items done, remaining time | nothing is lost |
| `runtime_profile.json` | the cores, memory, FFmpeg and Ollama found on the machine, and the values derived from them | written again by the next run |
| `tmp/` | temporary files | nothing is lost, when no run is active |
| `.lock` | shows that a run is active | leave it: an old one does not block anything |

To free space once the video is done, delete `segments/` first. After a successful export only the segments of that video
and of the last preview are kept, so going back to an earlier cut or resolution encodes its segments again. Delete
nothing while a run is active.

Of these files, only `runtime_profile.json` and `status.json` say nothing about your photos.

## Folders of the editor

The editor gives each media folder a working folder of its own, `projects/<name>-<hash>/`, with the files above and these:

| File | What it is | If you delete it |
| --- | --- | --- |
| `project.json` | the media folder and the settings | the editor opens the folder as a new project, with the default settings; the plan stays |
| `job.json` | the last job and how it ended | nothing is lost |
| `job_output.log` | what the last job printed | nothing is lost |
| `ui/thumbs/`, `ui/waveforms/` | thumbnails and waveforms | made again when needed |
| `ui/clips/` | previews of single clips | made again when needed; emptied every time the editor starts |

The command line can work on the same project: see [Projects](../guides/editor.md#projects).

## Folders of the evaluation

| Folder | What it is |
| --- | --- |
| `eval/<run_id>/` | a prepared [evaluation](../guides/evaluation.md#evaluation-on-your-vacation): previews, thumbnails, `review.html`, ratings and report. Private, except `eval_summary.json`, which is anonymous and meant to be shared |
| `eval/labels.json`, `eval/eval_history.json`, `eval/.salt` | your flags, the past cycles, and the secret that makes the summary anonymous |
| `synthetic-eval/` | the synthetic vacation of `evaluate synthetic` and its results; it can be deleted |
