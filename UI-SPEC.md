# Vacation Memories Editor — Specification of the interactive editor (UI)

Status: **approved** (decisions closed on 2026-11-14, section 16; `SPEC.md` updated, section 17). It extends `SPEC.md`: `SPEC.md` describes the application, the CLI and the containers, with short references to the editor; this document describes the editor in detail. The two must stay consistent.

Visual reference: `docs/ui-mockup/` (board "Layout B - lightweight", 1440×900, plus the screenshots). The mockup works on fake data, is HTML written for a design editor and **is not code to copy**. It is kept only locally (ignored by git), so everything normative is written here: the mockup is the reference only for the look (layout, spacing, components) of what this document does not describe in detail. Behavior is only what this document says. The mockup's "Video audio" lane was built after the other two (D5).

## 1. Goal

A local web application that drives the whole job: choose the input folder, set the options and run the analysis when it is missing, review the selected moments and a preview, optionally edit the final timeline, render the video. It replaces the CLI for everyday use and the hand editing of `edit_plan.json`, and absorbs "Milestone 4 — Review".

The editor is a front end, not a second implementation: analysis, planning and rendering are the existing CLI, run as child processes on the same files (section 6). The CLI stays complete, and a project can be continued from either of them.

It is not a generic video editor: it works only on what the plan can express and the renderer can produce. A feature without an equivalent in the plan and in the renderer is not built, not even hidden.

## 2. User flow

1. **Start.** The launcher (step U8, D15): a double click opens a Google Chrome `--app` window that asks the folders on the first start, starts the containers and shows the editor; its "Esci" button, or closing the window, stops them, with a dialog on screen until they are stopped. Or `docker compose up -d editor nginx`, then the browser at `http://127.0.0.1:8080`.
2. **Input folder.** The folders under the media root (`MEDIA_DIR`, mounted at `/media`), with the number of photos and videos and the state of their project: not analyzed, analysis incomplete, analyzed, plan edited, video rendered. Choosing a folder opens its project, or creates it (section 5). Subfolders are included, as in the scanner.
3. **Settings and analysis**, only when the project has no plan. The settings screen (section 7), then "Analyze": a job with progress (section 6) that ends with the plan already generated. With a plan, the flow goes straight to step 4; if the analysis is incomplete (new, changed or removed files), the editor says so and offers "Complete the analysis", which leads to the settings. The settings stay reachable from the top bar. "Change folder", next to the folder name on the settings screen, goes back to step 2.
   When the job ends, the progress screen leads to the **analysis report** (below) before the editor: "View the analysis report" is the main button, "Open the editor" the other one. When the analysis has problems a new run may solve (below), that main button shows a warning icon and lists them in its tooltip. The report stays reachable from the top bar (the list button, only when an analysis exists).
4. **Review.** The timeline with the selected moments; the Media panel with every candidate, selected, not selected and discarded; the preview of the whole video, rendered in low resolution by a job that starts by itself after every new plan (it can be stopped).
5. **Editing** (optional). Sections 10–13.
6. **Rendering.** "Export video" starts the final render (section 6). At the end the editor shows where the file is (path relative to `WORK_DIR`) and offers it for download.

**The analysis report** (`GET /projects/{p}/report`, section 9) tells whether a clip or a photo was analyzed badly. Order of the screen: summary cards (files, candidates, time, problems); **problems**, always first, each with what happened, what it means, what to do and, in a collapsible list, the files it names with the tool's message (paths relative to the project, never absolute); time per phase and cache use; discards by reason and duplicate groups; histogram of the technical score; AI coverage (analyzed, cached, failed, skipped by budget or after failures, never offered); audio; capture dates (range, days, files dated by `mtime`); formats (low resolution, variable frame rate, rotated); and a table of every file with its thumbnail, candidates and outcome, with the filter "only files with problems" and 100 rows per page. The texts of the explanations are catalog entries keyed by the problem `code`; an unknown code shows the raw message. A project analyzed before `candidates.json` version 3 shows what it has and says that the rest was not recorded.

When the analysis has **problems a new run may solve** (`analysis.problems` of the project, section 9: unreadable or undecodable files, AI frames that failed, timed out or were skipped, a changed folder), the report button of the top bar shows a warning icon, and its tooltip lists them with their counts. Problems a new run cannot solve (dates from `mtime`, blurred or repeated moments, moments never offered to the AI) stay in the report only. At the top of its problems the report then offers "Complete the analysis", which tries again only what is missing and leaves the plan alone (the "Analysis" job of section 6), "Regenerate the plan…", with the confirmation of section 5, and the settings; it says when the last run got no new answer from the model. After an analysis completed this way the report says that the plan is still the old one and offers to regenerate it, even with no problems left. A job started there stops a running preview first (never an export) and, if the last analysis used the AI, asks for the AI explicitly, so an Ollama that is off leads to the choice of section 6 and not to a plan that ignores the cached answers; completing the analysis offers no way without the AI, which would take its answers out of the report.

Going back: a change of the settings that alters the plan (duration, structure) regenerates it, after a confirmation, with a backup of the previous plan and the exclusions carried over (section 5). Resolution and aspect change only the rendering, as in `SPEC.md`, and do not regenerate the plan.

## 3. Constraints inherited from SPEC.md

- **Everything in Docker containers**, in development and in use. The interface is a **local web page** opened in the host's browser. No native window, no dependency on `DISPLAY` ("Headless execution" in `SPEC.md`). The server never opens a browser: the launcher does it, on the host, with a Google Chrome `--app` window (D15).
- **On the server without a display** the editor is reached through an SSH tunnel (`ssh -L 8080:127.0.0.1:8080 <server>`): the port is published only on the server's `127.0.0.1`.
- **No network**: the application makes no connection except the one to Ollama on the internal network, and the page **loads no external resource**. No Google Fonts and no CDN: fonts, scripts and icons are in the image, with compatible licenses (e.g. IBM Plex and Bricolage Grotesque, OFL). Icons are SVG: `.dockerignore` excludes `*.png` and the other media extensions from the build context.
- **Privacy and development data**: development and tests on synthetic media only. `MEDIA_DIR` stays `./dev-media`, which may hold several synthetic vacations as subfolders (generated by `evaluate/synthetic_media`). Claude Code does not open or list the folders with real media, nor the thumbnails, previews, plans and candidates generated from them (`<project>/ui/`, `candidates.json`, `eval/`). The trial on real data is up to the user.
- **Untouched originals**: media and music are mounted read-only; the editor writes only in the projects' workdirs.
- No new frameworks, libraries or services without a concrete reason ("How to work" in `SPEC.md`); every one of them is a decision of section 16.

## 4. Architecture

```
browser (host) ──► nginx ──────────────────► editor ─────────────► ollama
                   networks frontend          network backend      (backend + egress)
                   + backend                  (internal)
                   port 127.0.0.1:8080        ├─ JSON API (/api/…)
                                              ├─ static files of the interface
                                              └─ jobs: child processes `python -m vacation_memories …`
```

- **`serve` subcommand** of the existing CLI: `python -m vacation_memories serve`. Code in the `vacation_memories/editor/` subpackage (`server`, `projects`, `jobs`, `catalog`, `report` for the analysis report, `media` for thumbnails, waveforms and per-clip previews, `ids`, `errors`). The server serves the built interface from `vacation_memories/editor/static/`, which exists only in the image (see "Frontend").
- **HTTP server from the standard library** (`http.server.ThreadingHTTPServer`), consistent with "Stack" in `SPEC.md` (no HTTP library). Single-range `Range` requests are implemented for the video files, which the browser's `<video>` element needs for seeking. Progress by polling every second, no SSE (D8).
- **Jobs** (analysis and plan, preview, export) are **child processes of the existing CLI** (section 6): each one takes the project's workdir lock, writes `status.json` and its log as today. The server does not take the lock and only reads `status.json`. One job at a time in the whole editor: the machine is shared with Ollama. On SIGTERM the server stops the child's process group in an orderly way, within the time of "Signals, SSH sessions and resumes" in `SPEC.md` (target 5 s).
- **`nginx`** is the only service on two networks: `frontend` (new, an ordinary bridge with nginx only) and `backend`. It publishes only `127.0.0.1:8080`. It is a pure reverse proxy: no volumes except its configuration (`docker/nginx.conf`, read-only), it serves no files and logs no query strings. Unprivileged image with a pinned tag (e.g. `nginxinc/nginx-unprivileged`), `read_only` with a tmpfs for its temporary folders, `cap_drop: [ALL]`, `no-new-privileges`. Reason: an `internal: true` network cannot publish ports, and `editor` must stay without Internet access like `app`.
- **`editor` service**: the `runtime` image of `app` with the `serve` command, the same hardening (user, `init`, `read_only`, `cap_drop`, `no-new-privileges`, `stop_grace_period: 30s`) and the same volumes (`/media` and `/music` read-only, `/work`, `docker/compose.toml`). Only on `backend`. **No `depends_on` on `ollama` or `ollama-pull`**: the editor starts and works with Ollama stopped, and checks it only when the user chooses the analysis with AI. A healthcheck on `/api/health` lets the launcher wait for it.
- **The editing rules live in Python, in one place**: `planning/plan_rules`, built on `planning/transitions` (`layout_timeline` stays the only layout and duration function, shared by planner, renderer and editor). The interface does not reimplement them: it receives from the server the **limits** of every element (minimum and maximum duration, free intervals for the transitions, bounds of the moments, range of the music shift) and uses them for immediate feedback while dragging. The server **always recomputes and rechecks** on save. So the rules are tested with `pytest`.
- **Frontend** (D7, D10, D11): React and TypeScript, sources in `frontend/` (`package.json`, `package-lock.json`, `tsconfig.json` with `strict`, `src/`). Bundled with esbuild and type-checked with `tsc --noEmit`. Exact versions in `package.json`, installed with `npm ci` from the lockfile, licenses compatible (React is MIT). Plain CSS with the tokens of section 10, fonts and icons bundled from the repository.
  - **Build**: a Node stage of the Dockerfile (pinned image) runs `npm ci` and the build; the `runtime` stage copies only the bundle into `vacation_memories/editor/static/`. **Node is never in `runtime`.** The bundle is not committed: `frontend/dist/` and `frontend/node_modules/` go in `.gitignore` and `.dockerignore`. After a change of the frontend, `docker compose build editor`, as for `app`.
  - **Development**: a `ui-dev` service in the `dev` profile, on the same Node stage, with the repository mounted, for `npm run check` (`tsc`) and `npm test`. As in `dev`, the dependencies are installed in the image (outside the mounted folder) and change only by rebuilding it; `ui-dev` has no network and nothing is installed on the host.
  - **Types**: the plan and the API in one module (`frontend/src/api/types.ts`), checked against JSON fixtures of plans shared with `pytest` (`tests/fixtures/`).
  - **Language**: Italian by default, texts in language catalogs (D10).
- **Undo/redo**: on the client, snapshots of the plan (60 steps). The server keeps no history; it saves the plan at every confirmed change.

## 5. Projects and files

- A **project** is an input folder (relative to the media root) with **its own workdir**, `/work/projects/<slug>-<hash>/`: the slug comes from the folder name, the hash from its relative path, so two folders with the same name do not collide. One workdir per input, because cache, plan, `run_config.json` and lock belong to the workdir and the cache key is the path relative to `--input` (D9).
- The CLI works on the same project with `--input /media/<folder> --workdir /work/projects/<id>`. A CLI job on a project where the editor is running one exits with code 5, as today, and the editor shows the project as busy.
- Files of the project workdir: the existing ones (`cache.sqlite3`, `edit_plan.json`, `run_config.json`, `status.json`, `render_report.json`, `runtime_profile.json`, `run.log`, `segments/`, `tmp/`) plus:
  - `project.json`: input folder (relative) and settings (section 7), written atomically by the server;
  - `candidates.json`: written atomically **by the pipeline** after every analysis (`--analyze-only`, `--dry-run`, full run): the analyzed files (relative path, size, mtime) and every candidate with its id, type, source, `start`/`end`, scores (`final`, `technical_score`, `narrative_score` and components), `moment_type`, `category`, day, duplicate group and representative, discard reason (black, blurry, duplicate, …). The catalog reads this file: the server never reruns the analysis or the ranking and does not open `cache.sqlite3`;
  - `plan_history/`: copies of the plan taken before every regeneration (the last 30);
  - `ui/thumbs/`, `ui/waveforms/`, `ui/clips/`: caches of thumbnails, waveforms and per-clip previews, regenerable; `ui/clips/` is emptied when the server starts;
  - the videos: `<name>_preview.mp4` (preview) and `<name>.mp4` (export), default name `memories`.
- **"Analysis present"**: every readable media file of the folder is in `candidates.json` with the same size and mtime. Otherwise the analysis is incomplete and the editor offers to complete it (the cache makes the files already analyzed immediate). The AI coverage is reported apart: a time budget can leave it partial by design.
- **Plan regeneration** (full run or `--dry-run` from the CLI, or a change of the settings in the editor): before overwriting an existing plan the pipeline copies it into `plan_history/`, whatever it holds (a new order or a removed clip leaves no mark in the plan), and passes `excluded` to the planner, which does not select those moments again. The editor asks for a confirmation first. This rule applies to the CLI too.
- No absolute host path in the API responses: paths relative to the media root and to the music root, and opaque ids.

## 6. Jobs

| Job | Child process (CLI) | When |
|---|---|---|
| Analysis and plan | `--dry-run` with the project's options: `--input`, `--workdir`, `--duration`, `--structure`, `--aspect`, `--resolution`, `--assume-tz`, `--ai-time-budget` or `--ai-frames`, `--ai-timeout` and `--ai-samples-per-segment` when set, `--no-audio-analysis` when the sound is not to be analyzed, `--jobs`, `--hwaccel`, `--nice`, and `--require-ai` or `--no-ai` | after the settings of a new project; after a change of duration or structure; "Complete the analysis" in the settings of a project with no plan |
| Analysis | `--analyze-only` with the same options: `candidates.json` is updated, `edit_plan.json` is not touched | "Complete the analysis" in the report |
| Preview | `--render-only --preview --output <name>.mp4` (writes `<name>_preview.mp4`) | by itself after every new plan (setting, on by default); "Full preview" |
| Export | `--render-only --output <name>.mp4` | "Export video" |

- `--dry-run` already does the analysis (reusing the cache) and the plan, so no new pipeline mode is needed.
- **Renders**: the preview and the export also get `--no-ai`, `--aspect`, `--resolution`, `--jobs`, `--hwaccel`, `--nice` and, as `--music`, the first track chosen in the settings; a plan with its own `music` block ignores it.
- **AI**: before a job with AI the server checks Ollama as `doctor` does (reachable, model present). If it is not available the user chooses between waiting (e.g. model still downloading) and the analysis without AI. With AI the job gets `--require-ai`, so it never produces a result without AI silently; without AI it gets `--no-ai`. Review, editing and rendering never use the AI.
- **Progress**: `GET …/status` returns `status.json` (phase, items done and total, remaining time, state) plus the job type and, at the end, its exit code.
- **Stop**: SIGTERM to the child's process group, orderly shutdown with code 143. Running the same job again resumes it: the cache and the finished segments are reused.
- **The plan while a job runs**: during "Analysis and plan" it is read-only (a `PUT` gets 409). During an "Analysis" it can be saved. During a render it can be saved too, with a warning that the render uses the version read when it started.
- **Exit codes** shown as messages: 0 done; 2 invalid settings or plan, with the message; 3 final check failed (the `.partial.mp4` stays, as in `SPEC.md`); 4 missing requirements (FFmpeg, space; Ollama or model with AI); 5 project busy; 130/143 interrupted, resumable.
- **Per-clip previews** are not jobs: short FFmpeg runs of the server itself (same runner: `-nostdin`, process group), one at a time and one more for those over 30 s, so that a long one does not hold the others; they read only the media and write only in `ui/clips/`. They do not take the lock and do not write `status.json`.

## 7. Settings

Shown before the first analysis and reachable later from the top bar. Every field corresponds to a CLI option, with the same validation and error messages; the only one the interface adds is `auto_preview` (section 13). A new project starts with the defaults of the CLI, except the resolution (1440p instead of 1080p) and `--hwaccel` (`auto` instead of `none`).

- **Analysis**: AI automatic, yes or no (default automatic: with the AI if Ollama and the model are available, otherwise without, with the reason); AI time budget (`--ai-time-budget`, default 3000 s), or an exact number of frames (`--ai-frames`, under "Advanced"); analysis of the sound of the clips (`audio_analysis`, on by default; off: `--no-audio-analysis`); assumed time zone for the `mtime` fallback and for Android clips (`--assume-tz`, default `ASSUME_TZ` of the compose file). The model is shown but not chosen: it is `OLLAMA_MODEL` of the compose file, the one `ollama-pull` downloads.
- **Edit**: duration (`--duration`, same formats and limits, default 5:00), asked before the analysis because it sizes the AI budget; structure (narrative, chronological, or chronological with intro and closing); aspect; resolution; music (tracks from the music root, optional; only the first one is used, by a plan without a `music` block); preview after every new plan (`auto_preview`).
- **Advanced** (collapsed): frames per video moment the AI sees (`--ai-samples-per-segment`; empty by default: the value of the configuration, 1); time for one AI frame (`--ai-timeout`; empty by default: the value of the configuration, 120 s), `--jobs`, `--hwaccel`, `--nice`.
- **What each change requires** (as in `SPEC.md`): any AI option, the analysis of the sound or the time zone → analysis again (the cache keeps what is still valid); duration or structure → new plan (regeneration, section 5), no analysis; resolution or aspect → only the `output` of the plan and the rendering; music → only the `music` block of the plan.
- Saved in `project.json`. The child process receives them as CLI options, which take precedence over `docker/compose.toml` (precedence of "Headless execution" in `SPEC.md`).
- The `[selection]` table of the configuration file is not exposed: it stays an expert setting in TOML, except `ai_samples_per_segment`, through its CLI option.

## 8. Data model: `edit_plan.json`, schema 5

The plan moved to **`schema_version: 2`** with the editor, to `3` with the first version of the original audio of the clips, to `4` where each clip carries its own sound (D5), and is now **`schema_version: 5`**, where the cross-dissolve is gone and every transition lives inside one clip (D16). A v1 to v4 plan is migrated when read and rewritten as v5 at the first save; any other version is rejected (code 2), as today. Versions of the program before schema 5 do not read a v5 plan.

| Editor | Plan (v2 and later) |
|---|---|
| Sequence of the timeline (photos and moments in order) | `elements`, as today, in playback order |
| Identity of a clip (selection, undo, URLs) | `id` in every element, unique in the plan: the candidate id for the planner's clips, `user-<n>` for those added by the user. It does not change when the clip is trimmed |
| Photo with a changed duration (1–30 s, step 0.1 s) | `type: photo`, `duration` + `duration_origin: planner\|user` |
| Trimmed video moment (start, end) | `type: video`, `start`, `end`; the duration is `end − start`, as today |
| Moment added by the user (click on the video bar, ~6 s) | the same element, `origin: user` (default `planner`) |
| Deleted moment / hidden photo | `excluded: [ { source, start, end, reason: "user" } ]` at plan level (`start` and `end` null for a photo). Read by the planner when it regenerates the plan; ignored by the renderer |
| Music tracks (order, cuts, mute, fades) | `music: { tracks: [ { file, parts: [ { start, end, muted, fade_in, fade_out } ] } ], offset }`; `file` relative to the music root; the times of `parts` relative to the track |
| Music shift (positive = starts later; negative = skips the beginning) | `music.offset` in seconds |
| Transitions on the clips | `effects: [ { id, type, offset, duration, origin, color? } ]` **in the clip**, `offset` from the start of the clip; `type`: `fade_in` (from a colour), `fade_out` (to a colour), `dip` (to a colour and back, D1); `color`: an FFmpeg colour name or `#RRGGBB`, absent when black (D17); `dissolve` only in v1–v4 plans, migrated (D16) |
| Change between A and B | the `fade_out` at the end of A and the `fade_in` at the start of B, each an effect of its own clip (D16). In v1–v4 it was one `dissolve` in B with `offset: 0` that overlapped A |
| Fade from black at the start and to black at the end of the video | `fade_in` effect of the first clip and `fade_out` effect of the last one, written by the planner with the configuration defaults (1 s and 3 s). No longer global for v2 plans (D4) |
| "Hard cut" | no fade at that boundary (it is not an effect) |
| Sound of a clip (the "Video audio" lane, v4) | `audio: { start, end, volume, fade_in, fade_out, origin }` **in the video element**; no `audio`: the clip is silent |
| Requested duration (5:00), output | `requested_duration`, `output`, as today |

Notes:
- **Migration v1 → v2**: the `transition_in` of B becomes a `dissolve` in B with `offset: 0` and `origin: planner` (the 25% limit stays, D3); the global fades become the effects of the first and last clip, with the configuration values; the `id` comes from `source` and the extent; `music` is absent (the `--music` of the command line still applies). The rendering of a migrated plan is the same as today.
- **Music fade-out at the end**: the duration of the final `fade_out` effect if present, otherwise the configuration default (section 9 of `SPEC.md`, "in sync with the music's fade-out").
- **Sound of a clip (v4)**: `audio: { start, end, volume, fade_in, fade_out, origin }` in a video element; `start` and `end` are seconds of its **source**, inside the clip's `[start, end]`; `volume` from 0 to 1.5, in steps of a tenth for the user; `fade_in` and `fade_out` in seconds (default 0), together at most the stretch; `origin: planner|user`. A stretch of the user lasts at least 0.5 s (`plan_rules`). One stretch per clip. A photo never has it (code 2), and there is no plan-level `audio` block. The sound travels with its element: moving, removing and undoing need nothing. A trim cuts the stretch to the new edges (an edge that was at the edge of the clip follows the new one), shrinks the fades to fit (the fade-in first kept) and drops a stretch left under 0.5 s, with a notice. Merging two moments joins two stretches into one, from the start of the first to the end of the second, with the volume and fade-in of the first and the fade-out of the second; if only one had sound it is kept as it is. A clip added by the user is silent. The planner writes the sound from the segments with interesting sound (section 5b of `SPEC.md`).
- **Migration v3 → v4**: a v3 plan had `audio: { ranges: [ { start, end, volume, origin } ] }`, stretches of the timeline. When it is read, each range is laid on the clips under it with the plan's layout (default transition rules) and turned into source seconds. A clip under several ranges gets one stretch from the first to the last, at the highest volume, `origin: user` if any range was; fades are 0. A stretch under 0.5 s is dropped if the planner wrote it and lengthened to 0.5 s inside its clip if the user did. One exception: a user's piece that only spills into a dissolve, of a range that goes on in the video next to it, is dropped, because lengthened it would be heard after the dissolve.
- **Migration v4 → v5** (D16): a `dissolve` of `d` seconds in B becomes a `fade_out` at the end of the clip before B and a `fade_in` at the start of B, `d/2` each, with the dissolve's `origin`, shortened to the free space of each clip and dropped below 0.2 s. The clips no longer overlap, so the video gets longer; `planned_duration` and the `timestamp`s are computed again and a warning says so once. A v1 `transition_in` follows the same path.
- All times in seconds, with a tenth of a second of precision for the user's edits; the renderer rounds to frames.
- The plan stays **hand-editable** and renderable with `--render-only`, and the loading stays strict (unknown keys → code 2): the limits computed for the editor are never written into the plan, they travel next to it in the API.

## 9. API

All under `/api`, JSON. `{p}` is the project id.

| Method | Path | Use |
|---|---|---|
| GET | `/health` | The editor responds (healthcheck, launcher) |
| GET | `/ai` | Ollama reachable and model present, as `doctor` |
| GET | `/folders` | Folders under the media root (relative paths), number of photos and videos, state of the project |
| POST | `/projects` | Opens or creates the project of a folder; returns its id |
| GET | `/projects/{p}` | State: settings, analysis (files analyzed out of total, new or changed files, AI coverage, and `problems`: `code`, `severity` and `count` of those of the report that a new run may solve), plan present or edited, preview present or outdated, exported videos, running job |
| PUT | `/projects/{p}/settings` | Saves the settings, all or some of them; returns them with `requires`, what the change needs (`analysis`, `plan`, `render`, `music`: section 7); errors with the field |
| GET | `/projects/{p}/plan` | Current plan, `revision` and `limits` (an object next to the plan, keyed by element and effect id) |
| PUT | `/projects/{p}/plan` | Saves the whole plan. Requires `If-Match: <revision>`; returns the normalized plan, the limits and the warnings. Validation errors with message and field path. Atomic write. 409 with an outdated `revision`, during "Analysis and plan" or while another process uses the project; 428 without `If-Match`. `If-Match: *` overwrites whatever is on disk, after a copy in `plan_history/` |
| GET | `/projects/{p}/report` | The report of the analysis, built from `candidates.json` (`editor/report.py`): `present`, `recorded` (false for a file older than version 3), `summary`, `timing`, `discards`, `duplicates`, `quality`, `ai`, `audio`, `dates`, `formats`, `problems` (each with `code`, `severity` error/warning/info, `count` and the files it names with the tool's message) and one row per file with its candidates, discard reasons and AI outcomes. `{present: false}` before the first analysis |
| GET | `/projects/{p}/catalog` | From `candidates.json` and the plan: photos (groups by score, duplicates grouped, hidden, discarded), videos with their moments and `has_audio`, transition library, tracks of the music root, the colours of FFmpeg (`colors`: `name` and `hex`, D17) |
| GET | `/projects/{p}/thumb/{media}` | Thumbnail (`ui/thumbs/`, cache) |
| GET | `/projects/{p}/waveform/{track}` | Peaks of the waveform of a music track (`ui/waveforms/`, cache) |
| GET | `/projects/{p}/sound/{media}` | Peaks of the sound of a whole video, 10 per second up to 12000, on the video's own time (`ui/waveforms/`, cache); 404 for a photo, 422 `no_sound` for a video without an audio stream |
| GET | `/projects/{p}/clip/{element}` | Low-resolution preview of one element (`ui/clips/`, cache), with `Range`; a clip with `audio` plays its stretch with its volume and fades, without music and without the video's transitions |
| GET | `/projects/{p}/stretch/{media}?start=&end=` | Low-resolution preview of any range of a video, in the plan or not, in seconds of the video (`ui/clips/`, cache), with `Range`; `end` may pass the declared duration by 0.5 s; 400 `invalid_time` for a bad range, 404 for a photo |
| GET | `/projects/{p}/source/{media}` | Low-resolution preview of a whole video of the folder (`ui/clips/`, cache, made on first use), with `Range`; 404 for a photo |
| POST | `/projects/{p}/jobs` | Starts a job (`plan`, `analysis`, `preview`, `export` with the file name); returns its id; 409 if a job is running |
| GET | `/projects/{p}/status` | `status.json`, job type, exit code at the end |
| POST | `/projects/{p}/jobs/cancel` | Orderly stop |
| GET | `/projects/{p}/video/{name}` | Preview or exported video, with `Range`; download with `Content-Disposition` |

Rules:
- **Only requests from the editor's own page**: the server checks `Host` (`127.0.0.1:8080` and `localhost:8080`, configurable for a tunnel on another port), checks `Origin` on every non-GET request and requires `Content-Type: application/json`; no CORS headers. This protects against other web pages open in the same browser (DNS rebinding, cross-site POST).
- The server **does not trust** the limits sent by the client: it recomputes them.
- No absolute host path in the responses. Media and clips are named by **opaque ids** (a hash of the relative path or of the element id), so file names end up neither in URLs nor in the nginx logs.
- One editor at a time on the same plan; `revision` prevents overwrites from another tab.

## 10. Layout

**Before the editor**, two simple full-width screens in the same style: the folder list (section 2, step 2) and the settings with the progress of the analysis (section 7).

**Editor**: reference window 1440×900. It adapts to the browser width (useful minimum 1100 px); the Detail panel can be collapsed to 56 px.

```
┌ Bar: logo · project (folder, change) · job state · Undo/Redo · Duration 5:00 · Report · Settings · Export video ┐
├────────────────────────────────────────────────┬────────────────────┤
│ MEDIA   [Photos] [Videos] [Transitions] [Music] │ DETAIL (400 px)     │
│ (content of the tab, scrolls vertically)        │ (changes with the   │
│                                                 │  selection)         │
├────────────────────────────────────────────────┴────────────────────┤
│ FINAL TIMELINE: title · counter · P/V legend · music · ‹ › · zoom    │
│ ruler (clickable)                                                    │
│ Photos and videos (64 px) · Video audio (36 px) · Music (44 px)      │
└─────────────────────────────────────────────────────────────────────┘
```

The timeline has the three lanes of the mockup. The heights in the sketch are those of the items: a clip is 64 px tall in a 90 px lane (the strip under it holds the join markers), a sound 36 px in a 44 px lane, a music part 44 px in a 52 px lane; each item is 4 px below the top of its lane, and the ruler is 28 px tall.

"Lightweight" style: flat panels separated by a thin line (no bordered cards with rounded corners), outlined secondary buttons, a single filled button (Export). Media tabs underlined with the accent color.

### Style tokens

| Token | Value | Use |
|---|---|---|
| `--bg` | `#131415` | page and timeline background |
| `--panel` | `#1b1c1f` | Detail panel |
| `--panel2` | `#232529` | secondary fills |
| `--line` | `#34363b` | separators (decorative) |
| `--ctl` | `#6c6f77` | border of buttons and fields (contrast ≥ 3:1) |
| `--text` | `#eceae5` | main text (15:1 on `--bg`) |
| `--muted` | `#a9a69f` | secondary text (7:1 on `--bg`) |
| `--accent` | `#EDB458` | selection, video moments, main action (configurable) |
| `--blue` | `#79b8e6` | photos |
| `--onaccent` | `#1a1405` | text on the accent color |

Fonts: Bricolage Grotesque (titles), IBM Plex Sans (text), IBM Plex Mono (numbers, durations), all in the image.

### Minimum quality

- Text never below **12 px**.
- Normal controls **36 px** tall; click areas of **44 px** for list rows, thumbnails and round play buttons.
- Every action that needs a drag has a **single-click or keyboard alternative** (sections 11 and 12).
- Keyboard focus always visible (2 px white outline).
- Photos and videos are not told apart by color alone: on the clips a letter before the duration, taken from the language catalog (**F** foto and **V** video in Italian, D10), explained in the timeline row.
- State transitions in 140 ms, disabled with `prefers-reduced-motion`.
- Handles with `role="separator"` announce their value (`aria-valuenow`) and respond to the arrow keys.

## 11. Media panel (tabs)

**Photos**
- Photos grouped by interest score, which is `score.final` (0–1) of the candidate (collapsible groups, "Collapse all" / "Expand all"). Below them a collapsed "Discarded" group with the reason (black, blurry, duplicate): the user can still add them.
- **Interest threshold** slider (0–1): the photos below it are dimmed and announced as such. It does not hide them.
- Thumbnail with the score, the indicator of the grouped similar photos (×N), the "already in the timeline" mark and a button to **hide** the photo (it goes into `excluded`, with a "hidden photos" list and restore).
- Added to the timeline by dragging the thumbnail, or from the Detail panel with "Add to timeline". "Add all" per group.

**Videos**
- Collapsible rows. Every video shows a bar with its **moments** (what passed the analysis, dashed), the **clips** (what is in the timeline, solid, inside its moment) and the discarded parts (grey, outside the clips). Boxes never overlap and have their real width; on a long video the bar scrolls (at least 4 px per second). Rules in D18.
- **Click on a dashed or grey part**: selects it and shows its preview. On a dashed part the clicked point is remembered, and "Add here" adds about 6 s around it; a grey part is added whole.
- **Click on an empty point** of the bar (deleted, or where the analysis found nothing): adds a clip (~6 s, `origin: user`).
- **Dragging the edges** of a clip changes its start and end (limits: inside the video, without overlapping the neighboring clips, at least 1 s; also with the arrow keys).
- A dashed moment is dragged onto the timeline (about 6 s, on its best segment), a grey part whole; a whole video is dragged, or "Add the moments" clicked, to add about 6 s for every moment without a clip and with room for one (at least 1 s).
- **Deleting** a moment removes it whole, its clip and its dashed part, and nothing of its neighbours (its range goes into `excluded`, so the planner never chooses it again); "Remove from the timeline" only takes the clip out. Delete or Backspace deletes the selected dashed or grey part like the button; on a selected clip it only takes the clip out of the timeline. A deleted moment is **not listed any more**, not even dimmed: there is no "Restore deleted moments" (only Undo, right after). Hidden **photos** keep their "Hidden" group and "Restore".

**Transitions** (library)
- From colour, To colour; default durations from the single configuration (today 1 s and 3 s), plus Dip through a colour (D1, D16). The colour is chosen in a searchable list of FFmpeg's colours in the same tab, black by default, and applies to every transition added afterwards; the Detail panel of a transition changes the colour of that one (D17).
- They are **dropped on a clip** in the timeline (section 12). Click alternatives: selecting a clip shows the buttons "From colour at the start", "To colour at the end"; selecting a library transition, the "Apply…" button puts it wherever it makes sense (From colour on the first clip, To colour on the last).

**Music**
- The tracks of the music root with their duration and the "In the video · N" mark. They are **dragged** onto the music lane. "Restore deleted", "Add tracks" (chooses files of the music root).

## 12. Timeline

**Structure and scale.** Three lanes on the same time axis: *Photos and videos*, *Video audio* and *Music*. Visible window `WIN = max(90, ceil((total + 5) / 10) × 10)` seconds; ticks every 10 s (20 s if `WIN > 150`). **Zoom 1×–6×**; also with Ctrl and the mouse wheel, around the pointer; above 1× a horizontal scrollbar appears; ‹ › buttons to scroll; the lane labels stay fixed. The **ruler** is clicked or dragged to move the playhead (also with the arrow keys, ±1 s, Shift ±5 s).

**"Photos and videos" lane**
- Clips are laid out in sequence. They are **reordered by dragging** (insertion mark) and added by dragging from the Media panel.
- Duration of a **photo**: two handles (visible only with the photo selected), 1–30 s, step 0.1 s; arrows ±0.1 s (Shift ±1 s); alternatively the "Duration" slider in the Detail panel.
- Duration of a **video moment**: not changed here, it follows from the trim of the moment (Videos panel or Detail).
- Empty: message "The timeline is empty. Drag photos and moments here from the Media panel."
- **Joining moments**: two consecutive clips that are moments of the **same video** whose edges touch (`end` of the first = `start` of the second, within 1 ms) can be joined into one clip: the "Merge with the next" button of the Detail panel, or the **marker on the seam**, a small button in a strip under the clips (it never covers a clip) and, for the same two moments, on the **bar of the video** in the Videos tab, in a strip under the bar (it never covers a handle). The result keeps the id and the start of the first and takes the end of the second; it is `origin: user` if either was. What sat on the seam goes (the `fade_out` of the first and the `fade_in` of the second) with a notice and Undo; the other transitions stay, those of the second shifted by the length of the first. Nothing goes into `excluded`: the bar shows one clip in one moment, and removing the joined clip leaves what the analysis found there, ready to be added again (D18). It is one step of the history. Nothing is joined that is not touching, not in the same video, not a video, or not the next clip.
- **Cutting a moment**: the scissors button of the timeline toolbar (`aria-pressed`) turns on the cut mode, which stays on for several cuts until the button is clicked again or Esc is pressed. In the mode the pointer is a crosshair over the video clips and a guide line follows it; a click on a video clip cuts it there instead of selecting it, and clips are not dragged. The time is on the grid of a tenth of a second and each half must last at least the server's minimum moment length (no guide closer to an edge); photos cannot be cut. The first half keeps the id, the second is a new `user-<n>` moment right after it, both `origin: user`; the length of the video does not change and nothing goes into `excluded`. The `fade_in` and the dips stay with the half that holds them, the `fade_out` goes to the second one; the stretch of sound is cut to each half, with no fade at the cut (the first's `fade_out` and the second's `fade_in` are 0) and a piece under the minimum is dropped with a notice. It is one step of the history, and the second half is selected. There is no keyboard way to cut.

**Transitions as overlays on the clip** (in the upper band of the clip)
- Position (D1, D16): `fade_in` at the start of the clip, `fade_out` at the end, a `dip` anywhere. An effect dropped elsewhere snaps to the nearest allowed position.
- Limits (D3): an effect does not leave the clip, does **not overlap** the other effects of the same clip, lasts **at least 0.2 s** and at most the free space of its own clip. Lengthening a transition never touches the next clip or the length of the video (D16).
- They **move by dragging**, also onto another clip (the position is recomputed in the nearest allowed free space); arrows ±0.1 s.
- With the transition selected two **handles** appear (start and end), and in the Detail panel the "Duration" and "Starts at" sliders.
- If a clip gets shorter the transition shrinks by itself; below 0.2 s it is removed, with the "Element removed · Undo" notice.
- Removal: "Remove transition" button, or Delete key; a hard cut is simply a boundary with no fade, so there is no library item for it.
- **Clarifications (U6)**: a clip has one `fade_in` and one `fade_out`, so putting one where another of its kind is replaces it (D16: the `fade_out` of A and the `fade_in` of B do not touch each other); a click alternative for the `dip` ("Dip to black here") puts it at the playhead when it is on the clip, in the middle otherwise; "Apply" has nothing to do for the `dip`.

**"Video audio" lane**
- Under every video clip, the waveform of its source between the clip's `start` and `end` (silence where the sound of the video is over). The heard stretch is drawn in color, with its fades as ramps; the rest is dimmed. Photos have nothing. A video without an audio stream says "No sound" and has no controls. While the waveform loads, or if it fails, the heard stretch is still drawn and the controls work.
- A click selects the **sound** of the clip, a selection apart from the clip itself.
- With a heard sound selected, two **handles** move the start and the end of the stretch inside the clip, at least 0.5 s apart; arrows ±0.1 s (Shift ±1 s).
- Delete or Backspace turns the sound off, with the "Element removed · Undo" notice.

**"Music" lane**
- The tracks are laid out in sequence and are dragged by their name to change their **order**; every track is **cut** at the playhead into parts, with mute, fade-in and fade-out, and "Delete part" (the following ones shift; if it was the last part, the track leaves the video).
- **Shift**: by dragging the body of a part, with the arrows ±0.1 s (Shift ±1 s), or with the "Shift" slider in the Detail panel; "Move the music back to the start". The value is `music.offset`.
- **Limits and clarifications (U6)**: a part lasts at least a second (`limits.music.min_part`, checked on save like the rest) and its two fades fit in it; the "Add tracks" button of the Music tab adds every track of the music root that is not in the video, and each row has its own add button; "Restore deleted" puts back, as parts, the stretches of the tracks in the video that no part covers (the plan keeps no record of what was deleted, so this is what it can tell); a track that leaves the video (its last part deleted) comes back with the add button.
- **Beyond the end of the video**: the music stays visible, dimmed, after the "end of video" line; **in the export it is cut** at the end of the video with the final fade-out (section 8). "Show all the music" button to see the whole tracks.

**Undo / redo and notices**
- Undo and redo cover every change to the plan (clips, durations, trims, exclusions, music, transitions, the sound of the clips), 60 steps; several changes in the same gesture (a drag, a slider) count as one. A trim of a moment and the edges of a clip's sound are worked out at every step from the plan as the gesture found it: going too far and back in one drag loses neither sound, fades nor transitions, and the notice of what was removed stays only while it is gone.
- After a removal a notice appears at the bottom, "Element removed · Undo", for 7 s.
- Not undone: selection, zoom, playhead position, open tabs, settings (which have their own confirmation).

**Shortcuts** (when the focus is not in a text field): Ctrl+Z undoes; Ctrl+Shift+Z or Ctrl+Y redoes; Space starts and stops playback; Delete or Backspace removes the selected element (a dashed or grey part of a video bar is deleted, section 11); Alt and the left or right arrow move the selected clip one place; Esc clears the selection (or leaves the cut mode); arrows on the selected handle or bar move it by 0.1 s (Shift 1 s).

## 13. Detail panel and preview

It changes with the type of the selected element: photo, video, moment, the sound of a clip, music part, track, transition (from the library or on the timeline), whole timeline. It shows: preview, scores (interest = `final`, narrative, technical), information, specific controls and actions (sections 11 and 12), with a help text explaining the effect.

**Moment** (a dashed or grey part of a video bar, D18): preview of the whole part, from the clicked point; scores, date, description, type and category of its best segment; its state (partly in the timeline, available, or why it was discarded); "Add here" (a grey part: "Add to timeline") and "Delete moment". The detail of a video lists the moments of its bar.

**Sound of a clip**: the preview of the clip, the waveform of its stretch of the video, start and end of what is heard (from the start of the clip) and the origin; "Volume" (0–150%, steps of 10%), "Fade-in" and "Fade-out" (0.1 s; each as far as the other leaves), and "Turn sound off". On a silent clip, "Turn sound on" makes the whole clip heard at 100%. A video without an audio stream only says so.

**Whole timeline** (no selection): current duration against the requested one (`mm:ss of 5:00`, computed by `plan_rules`, D2), number of photos and moments, transitions, music, format; job progress; "Full preview" and "Export video".

**Preview.** In the mockup it is simulated. In the real editor:
- single clip: low-resolution preview generated by the server (`/clip/{element}`, in `ui/clips/`, cached), played with the browser's video element;
- **a moment of a video bar and a whole video** are played in the same way (`/stretch/{media}` and `/source/{media}`, same cache and same player), so every selection of a video shows a preview. They are not on the timeline: playing them does not move the playhead. The first request for a long video waits for the FFmpeg run, with the player's loading state. Photos outside the timeline keep the thumbnail.
- whole timeline: the Preview job (`--preview`: short side 540 px, 24 fps), started by itself after every new plan. After an edit it is marked **outdated**, with "Update preview". It is not real time, and the button says so.

The playhead follows the actual playback; the mockup's playhead running without video is a simulation.

**Clarifications (U7).**
- **The preview of the whole video** starts by itself when the analysis job that makes a plan ends well, if the `auto_preview` setting (a project setting in `project.json`, on by default, in "Edit" of the settings, no CLI option) is on and nothing else is running. "Full preview" and "Update preview" in the summary start it by hand. It is marked outdated when the plan on disk is newer than the video or when the plan changed since the revision the preview job started from (the job records `plan_revision`, so a plan saved during the render counts); the mark is in the top bar and in the summary.
- **The export** is the "Export video" button of the top bar (also in the summary): a dialog asks for the name (the server's rule, mirrored by the page; the name of the last export is offered again, and a name already in use is announced, since the render replaces it), shows the progress with the stop button, and at the end says where the file is (`path`, relative to `WORK_DIR`, in every entry of `exports`) with the download. The button is off, with the reason, while a job runs, while the project is busy, with no valid plan and while the edits are not saved yet (the render reads the plan on disk). A render keeps the plan it read when it started: while it runs, a saved change is flagged in the summary and in the dialog, and a finished export tells when the plan changed after it.
- **Failures**: code 3 shows the CLI's message and offers `<name>.partial.mp4`; the other codes show their message and the log line; a stopped job (143) is not shown as a failure and starts again with the same name.
- **The preview of a clip** is asked for again a moment after the last change of the clip (trim, duration, sound), so a slider makes one request, not one per step; if FFmpeg fails the player offers a retry.

## 14. States and edge cases

- **Empty or in progress**: the editor opens on an empty or populated plan; with no plan yet it shows the analysis progress.
- **Analysis incomplete** (new, changed or removed files in the folder, interrupted job): the project says so and offers "Complete the analysis". Removed files: their clips are marked as missing.
- **Ollama not available** for an analysis with AI: choice between waiting and continuing without AI (section 6). Without AI the report and the project say so.
- **Insufficient material**: the planner's warning (shorter video, with the reason) is shown with the plan.
- **Total above or below the requested duration**: the counter shows `duration / requested`; the tolerance is the one of `SPEC.md` (±5%). Outside it: a warning, not a block.
- **Element no longer in the media** (moved file): clip marked as missing, left out of the render with a warning, not removed.
- **Plan changed elsewhere** (different `revision`, e.g. a CLI run): message and a choice between reloading and overwriting (the overwritten version goes into `plan_history/`).
- **Project busy** (lock held by a CLI job): read-only until it ends.
- **Rendering in progress**: the editor stays usable; "Export" is disabled; progress bar from `status.json`; the render can be stopped.
- **Check failed** (code 3) or missing requirements (code 4): the message of the CLI, and for code 3 the `.partial.mp4` is offered for inspection.

## 15. Development plan (steps for Claude Code)

Every step: only one at a time, then stop and report (tested / run but not tested / not verified), as in `SPEC.md`. **A single branch for all the steps**, `feature/wui_implementation`, from U1 to U8: every step ends with its own commits, made by the user after the report, and the branch is merged into `develop` only after U8, with no intermediate merges. For every step read "How to work", "Privacy and development data" and "Constraints" of `SPEC.md`, sections 1–4 of this document and the sections in the table; for U4–U7 also `docs/ui-mockup/`.

| Step | Content | Reads |
|---|---|---|
| **U1** | **Data model and rules.** Schema v2 (section 8) and migration from v1; `plan_rules` with all the limits (photo duration, trims, free spaces of the transitions, range of the music shift) on top of `layout_timeline`; single duration computation; `candidates.json`; `excluded` read by the planner; backup in `plan_history/` before a regeneration. No renderer change: a v2 plan without new features renders as today. | this doc 5, 8, 12, 16; `SPEC.md` pipeline 6, 7 and 8 ("Transitions"); CLI ("Execution modes and subcommands") |
| **U2** | **Renderer for v2.** Effects (`fade_in`, `fade_out` on any clip, canonical `dissolve`, `dip`), music with several tracks, parts, mute, fades and `offset`, cut at the end of the video with the fade-out; music root with `--music` relative to it; preview report in `render_report_preview.json`. | this doc 8, 12, 16; `SPEC.md` pipeline 8 and 9; "Resolution and format" |
| **U3** | **Server and compose.** `serve` subcommand, projects, jobs as child processes, the API of section 9 (per-clip previews and video download included), `Range`, `Host`/`Origin` checks, thumbnails and waveforms cached, `editor/static/` served (a placeholder page until U4); `editor` and `nginx` services, `frontend` network, `app` in the `cli` profile (D13). API tests with an HTTP client on synthetic vacations. | this doc 5, 6, 7, 9, 14; `SPEC.md` "Headless execution", "Docker image and Docker Compose", CLI |
| **U4** | **Flow and read-only interface.** Frontend toolchain (section 4: `frontend/`, Node build stage, `ui-dev`, `npm test`, Italian catalog); folder and settings screens, analysis progress, editor layout with Media, Detail and timeline (zoom, scrolling) on the real data, preview playback; bundled fonts; no external request. | this doc 2, 7, 10, 11, 13, 14, 16 (D7, D10, D11) |
| **U5** | **Basic editing.** Adding, reordering, removing, photo durations, trims of the moments, exclusions; save with `revision`; undo/redo and shortcuts; plan regeneration from the settings with confirmation. | this doc 11, 12, 14 |
| **U6** | **Music and transitions.** Music lane (order, parts, mute, fades, shift); transitions with the click alternatives. | this doc 11, 12 |
| **U7** | **Preview and export.** Preview after every plan, outdated mark, per-clip previews in the interface, export with name, progress, stop, download, error states. | this doc 6, 13, 14 |
| **U8** | **Single-file launcher** (D15). `scripts/launcher.py`, standard library only, built into one executable with PyInstaller (`launcher-build` service, `scripts/build_launcher.py`) that embeds `compose.yaml` and the files it needs. First start: a setup page in a Chrome `--app` window asks the folders (`MEDIA_DIR`, `MUSIC_DIR`, `WORK_DIR`, time zone, model), the image is pulled from Docker Hub (the window shows a grid with the state of the image and of each container, parsed from the compose output), `editor` and `nginx` start with `--wait`, then Ollama, shown in the same grid, and the window waits for the model download (`ollama-pull`) to end, never fatally; closing the window runs `docker compose stop`. `--install-desktop` adds the menu entry. The trial on the real PC and the publication of the image are up to the user. | this doc 2, 3, 4, 16 (D15) |

**Tests** (all on synthetic data):
- `plan_rules`: every limit with edge cases (minimum and maximum duration, adjacent moments, free spaces of the transitions, negative and positive `offset`, deleted music part with shifting); the computed duration equal to the renderer's.
- Migration v1 → v2 of a hand-written plan, with `transition_in`: same layout and same duration as v1; v2 plan with unknown keys rejected.
- Regeneration: backup in `plan_history/`, `excluded` respected by the planner, a backup also for a plan without recognizable edits.
- `candidates.json`: every analyzed file and candidate, discard reasons, no absolute paths.
- Rendering: music beyond the end of the video cut with the fade-out; effects within the limits; fade to black of a clip of uniform color (last frame black, the next clip starts at full color); `fade_out` in the middle of the timeline; several tracks with `offset`.
- API: `If-Match` with an outdated `revision`; invalid plan with a clear message and the field path; 409 during "Analysis and plan"; no absolute paths and no file names in the responses and URLs; requests with a foreign `Host` or `Origin` or without `Content-Type: application/json` rejected; `Range` on the videos.
- Jobs: start, progress, stop with 143 and resume; exit codes turned into messages; with AI and Ollama missing → code 4 and no silent result without AI.
- The editor starts and serves the page with Ollama stopped.
- Built bundle and served page: **no external `http(s)` reference** (fonts included), automatic check on `frontend/dist/` and, in `scripts/test-docker.sh`, on the page served through nginx.
- Client (`npm test` in `ui-dev`, `node --test` on the modules compiled by esbuild): undo history, timeline geometry and snapping, conversion of the server's limits into drag bounds; `tsc --noEmit` without errors; the plan types against the shared fixtures.
- Static accessibility check without a real browser: components rendered with `react-dom/server` on fixture data (labels of the controls), text ≥ 12 px in the CSS, contrast of the tokens.
- Language catalogs: every catalog has every key of the Italian one (also a `tsc` error) and every server error code has a text.
- Launcher (`tests/test_launcher.py`, in `dev`, with fakes for Docker and the browser): compose command lines and their order (pull only when the image is missing, `up -d --no-build --wait editor nginx`, Ollama after the editor, the wait for `ollama-pull` and never fatal, `stop` on close, also after a failed start and only once a start in progress has ended, the check that nothing is still running and its one retry), the close (which window stays or opens, the closing and stuck states, `/api/quit` and the `?quit=` of the editor's address), `--project-directory` and `--env-file` always present, `COMPOSE_FILE` overrides, payload extraction, validation of every answer, the setup server (token, `Host`, `Origin`, `Content-Type`, CSP, no external resource), saved answers and `--reconfigure`, Chrome command line, single instance, notifications, desktop entry. `docker compose run --rm -T launcher-build` builds the executable and runs `--version`, `--self-check` and `--help` on it. The real double click, the pull from Docker Hub and the glibc of the host are up to the user.
- Compose and `scripts/test-docker.sh`: only `nginx` publishes a port, only on `127.0.0.1`; `editor` only on `backend`, without Internet and without `depends_on` on Ollama; a bare `docker compose up` does not start `app`; `docker compose run --rm app doctor` still works; the editor responds through nginx.

## 16. Decisions (closed on 2026-11-14)

All approved as proposed, except D7 (React and TypeScript instead of Preact + htm) and D10 (Italian as the default language, more languages later), changed by the user. D11 is adapted to TypeScript.

**D1 — Transitions not at the edges of the clip.** The mockup lets them go anywhere; FFmpeg has no natural equivalent of a dissolve or fade in the middle of a clip. Decided: `fade_in`, `fade_out` and `dissolve` only at the edges (an effect dropped elsewhere snaps to the nearest edge); in the middle only an explicit `dip` type (to black and back), so that nothing is reinterpreted silently.

**D2 — Total duration with dissolves.** `SPEC.md` (section 8) overlaps the clips and shortens the total by the dissolve; the mockup simply adds the durations. Decided: the counter always shows the value computed by the shared function (`plan_rules`), which subtracts the overlaps.

**D3 — Limit on the duration of transitions.** `SPEC.md` imposes `d_eff = min(d, 0.25 × t_min)` on every transition; manual ones must be able to reach the edges of the clip. Decided: the 25% limit applies to the transitions with `origin: planner` (migrated v1 plans included, so nothing changes for them); for `origin: user`, "inside the clip, no overlap with the other effects of the clip, at least 0.2 s, and a dissolve inside the free space of both clips". The renderer still reduces out-of-limit transitions written by hand, with a warning, and records in the report what it applies.

**D4 — A single representation of the transitions.** Decided: `effects` replaces `transition_in` (schema v2) and the v1 plans are still read; a dissolve is stored once, in the incoming clip with `offset: 0`; the global fades from and to black become effects of the first and last clip.

**D5 — Original audio of the videos.** The "Video audio" lane needs the original audio, and section 1 forbids building features the renderer does not support. Decided: no lane and no `audio` block in steps U1–U8; both come with Milestone 3 (schema 3, trivial migration). The `audio` block (section 8) is built first, with the planner and the renderer; the lane in the editor comes after. The ranges are free stretches of the timeline in the plan; the edits of the clips move them with the clips (section 8). **Update (2026-11-29, after U8):** the lane is built, and the sound moved into the clips (schema 4): one stretch per clip, with its volume and fades, edited apart from the picture. Ranges of the timeline could not keep two levels across a dissolve and had to be moved back under their clips after every edit.

**D6 — Music with several tracks, parts and shift.** `SPEC.md` (Milestone 1) has a single track adapted to the duration. Decided: the renderer supports several tracks, parts and `offset` in U2; a single track without changes keeps the behavior of `SPEC.md` (cut with fade-out, or loop with crossfade). The plan saves the path relative to the music root (`music_dir` setting, `/music` in the compose file), so it stays valid between the development PC and the server.

**D7 — Frontend.** Decided by the user: **React and TypeScript**, with a build phase (section 4, "Frontend"). Bundler esbuild, type checking with `tsc --noEmit` and `strict`; no Vite and no development server. No other framework, component library, state library or CSS framework without a concrete reason ("How to work" in `SPEC.md`). Current stable versions, pinned exactly in U4 with their licenses.

**D8 — HTTP server.** Decided: standard library, polling, single-range `Range` implemented by hand; no framework, no SSE.

**D9 — Projects and input folder.** Decided: one workdir per input folder in `/work/projects/<slug>-<hash>/`; the choice is limited to the folders under `MEDIA_DIR` (for another tree, change `MEDIA_DIR` in `.env`). The CLI keeps `/work` as its default workdir.

**D10 — Language of the interface.** Decided by the user: **Italian by default**, other translations possible later.
- One catalog per language: `frontend/src/i18n/it.ts` is the reference. Keys and code are in English; only the values are in the language (the "everything in English" rule covers code and documentation, not the catalog values).
- The type of the messages comes from the Italian catalog, so a new language is one more file whose completeness `tsc` checks. Dates, numbers and durations are formatted with `Intl` in the catalog's locale.
- Only the Italian catalog is written now. With more than one, a language selector appears in the settings; the choice is saved in the browser, Italian when nothing is saved (no detection from the browser).
- The server returns messages in English with a code, which the interface translates; for an unknown code it shows the English message.

**D11 — Tests of the client logic.** Decided: that logic (undo history, timeline geometry, snapping, use of the limits) in pure TypeScript modules without DOM, compiled with esbuild and run with `node --test` (`npm test` in `ui-dev`). Node only in the build stage and in `ui-dev`, never in `runtime`.

**D12 — Access on multi-user machines.** On `127.0.0.1` any local user of the server can reach the editor and the photos. Decided: no authentication, a documented limit (single-user machine or a server with trusted users); if needed later, a random token generated at start and required as a cookie.

**D13 — `app` service in the `cli` profile.** With `app` outside any profile, a bare `docker compose up` would start it with no arguments, that is a full job on `MEDIA_DIR`. Decided: `app` in the `cli` profile (`docker compose run --rm app …` keeps working, because a service named explicitly enables its profile); README and launcher always name the services.

**D14 — Browser tests with Playwright.** Added at the user's request, after U5 (the first step with drag and drop, handles and focus that the static checks cannot exercise). Decided: a `e2e` service in the `dev` profile, built from the pinned Playwright image (Chromium only there, Node 24 stays out of `runtime`), with `@playwright/test` pinned in `frontend/e2e/package.json` and its lockfile (Apache-2.0). It shares the network of `nginx` (`network_mode: service:nginx`), so the page is `http://localhost:8080` and the checks of `Host` and `Origin` are the real ones; it publishes no port, mounts only the repository and has no `MEDIA_DIR`. The tests work on a synthetic vacation (`dev-media/e2e-vacation`, made by `frontend/e2e/make_media.py`) and, from U6, on two synthetic tracks (`dev-media/e2e-music`, made by the same script and given to the editor as its music root with `MUSIC_DIR=./dev-media/e2e-music`, so the editor never lists the real music folder), prepare their plan with the real analysis job (no AI) and look at the page and at the plan the server saved. They run on request (`MUSIC_DIR=./dev-media/e2e-music docker compose run --rm -T e2e npm test`), not in `scripts/test-docker.sh`, which only checks the service's configuration. Each later editor step adds its own specs.

**D15 — Single-file launcher with a Chrome window.** Added at the user's request for U8, replacing the `.desktop` file with `xdg-open`, which cannot tell when the user has finished. Decided:
- **Window**: a Google Chrome `--app` window with its own profile (`~/.config/vacation-memories/profile`), so the launcher can wait for the process and run `docker compose stop` when it ends (also on SIGINT/SIGTERM/SIGHUP). It exits only when the containers are stopped: it first waits for a start still in progress to end (cancelled, at most 20 s), then stops the stack and checks with `docker ps` that nothing of the project is running, with one more attempt if something is. All that time a modal dialog of the launcher's page is on screen, with one row per service, and the window closes only when every container is stopped; if one may still be running, the dialog stays with the error and a "Close" button. The editor opened by the launcher has an "Esci" button: after a confirmation it goes to the launcher's quit page, whose address (with the server's token) the launcher passes in `?quit=` and the editor accepts only as `http://127.0.0.1:<port>/#quit=<token>`. A click on the window's X cannot be intercepted, so the launcher then opens a small window with the same dialog (also for a signal while the editor is shown). Desktop notices (`notify-send`) are only for what no window can show: browser not found or not starting, and the hint of the fallback. A webview (`pywebview`, WebKitGTK) was rejected: it needs GTK, WebKit2GTK and the H.264 GStreamer plugins on the host, the `<video>` with `Range` is fragile there, and the Playwright tests of D14 run on Chromium. Chrome is the only host requirement besides Docker Engine and Compose, and only for the launcher: the containers and the server do not depend on it and still open nothing. **Fallback without Chrome**: the page opens in the default browser with `xdg-open`. That gives no sign of the close, so the launcher stays running until "Esci" in the editor or `--stop` (menu action "Stop Vacation Memories", or SIGTERM/Ctrl+C), which stops the containers; `--stop` also stops what a launcher that was killed left up. A browser asked for with `--browser` and not found is an error, not a fallback.
- **One file**: `scripts/launcher.py` uses the standard library only and is built with PyInstaller, a **build-time tool** in the `launcher-build` service (`dev` profile, pinned in `requirements-launcher.txt`, no network at run time, the repository mounted, output `dist/vacation-memories`, never in `runtime`). The executable embeds `compose.yaml`, `compose.intel-gpu.yaml`, `compose.selinux.yaml`, `docker/nginx.conf` and `docker/compose.toml`, plus `dist_config.json` with the image repository (`IMAGE_REPO`, no default) and the version (`APP_VERSION`). At each start it extracts them into `~/.local/share/vacation-memories/<version>/`, because the bind mounts need paths that outlive the process, and runs `docker compose --project-name vacation-memories-app --project-directory … --env-file …`. It is built on an old glibc (`python:3.12-slim-bullseye`, 2.31) so it runs on older hosts too.
- **Images from Docker Hub**: `nginx` and `ollama` are public pinned images; `app` and `editor` use `${VM_IMAGE:-vacation-memories:local}` (compose default unchanged), which the launcher sets to `<IMAGE_REPO>:<version>`; it runs `docker compose pull editor` when the image is not on the machine and `up -d --no-build`. The image is published by the `publish-image` job of `ci.yml` on a `vX.Y.Z` tag, after both test jobs pass, as `<namespace>/vacation-memories:<version>` and `:sha-<commit>` (plus `X.Y`, `X` and `latest` unless the version is a pre-release): the namespace comes from the repository variable `IMAGE_NAME`, `<namespace>/vacation-memories` without a registry prefix (the name after the slash is not read, `scripts/build.sh` sets it), and the login uses the secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`. The `release` job of the same workflow then builds the launcher with `IMAGE_REPO` set to the same value and attaches it, as `vacation-memories-<version>-linux-x86_64` with its `.sha256`, to the GitHub release of the tag, whose notes are the `## [<version>]` section of `CHANGELOG.md` (a missing or empty section fails the `tests` job first, so nothing is published); a version with a hyphen is a pre-release. Publishing by hand (`docker build --target runtime`, `docker push`) still works; the build service never logs in or pushes.
- **Environment variables**: asked on the first start, because a double click has no terminal, in a page served by the launcher on `127.0.0.1` (random port, token, `Host` and `Origin` checks, a CSP with a nonce, no external resource) and shown in the same Chrome window, which then goes to `http://127.0.0.1:8080` (with `?quit=`). Asked: `MEDIA_DIR` (must exist), `WORK_DIR` (default `~/VacationMemories`; new, empty or already used by the application, never the home folder or one above it, never inside `MEDIA_DIR`, which the containers could not notice), `MUSIC_DIR` (optional: empty means an empty folder in the data directory, because compose binds with `create_host_path: false`), `ASSUME_TZ`, `OLLAMA_MODEL`, and the Intel GPU and SELinux overrides, pre-filled from `/dev/dri` and `/sys/fs/selinux/enforce`. Each folder field has a "Browse…" button: a folder browser in the page, fed by `GET /api/dirs` (same token and `Host` checks; it lists only visible subfolders), because a browser file dialog never gives the absolute path. Computed: `HOST_UID`, `HOST_GID`, `APP_VERSION`, `VM_IMAGE`. The answers are saved in `~/.config/vacation-memories/answers.json` and written for compose to `compose.env` (mode 0600); the repository's `.env` is never read or written. `--reconfigure` (and the menu action) asks again.
- **Removal**: `--uninstall` (command line only: the editor runs in a container that sees neither `~/.config` nor `~/.local/share`, and the launcher window disappears once the editor is ready). It runs before the log file is opened, stops a running launcher as `--stop` does, then `docker compose down --remove-orphans` and deletes `~/.config/vacation-memories/`, `~/.local/share/vacation-memories/` and the menu entry. `--remove-images` (also the images of other versions, by the repository of `dist_config.json`), `--remove-models` (the external volume `vacation-ollama-models`, shared with a repository installation) and `--remove-work-data` (only what the application writes at the top of `WORK_DIR`, never the folder's other files; in `projects/` only the folders named like a project that hold a `project.json`, and nothing but those if `WORK_DIR` is the home folder, which earlier versions accepted; it holds the exported videos, so it asks for a confirmation or `--yes`) are opt-in; `--all` is the three. A failed Docker command is a warning, not a stop. `MEDIA_DIR` and `MUSIC_DIR` are never touched.
- **Not decided here**: the Docker Hub namespace and image name, which are the user's (the `IMAGE_NAME` variable).

**D16 — Transitions inside one clip (supersedes D2, D3, D4 and the dissolve part of D1).** Added at the user's request: lengthening a transition invaded the neighbouring clips, because a `dissolve` was written in the incoming clip but overlapped the end of the previous one. Decided:
- **No cross-dissolve.** The `dissolve` effect is removed. What remains are `fade_in`, `fade_out` and `dip`, each inside one clip. Clips never overlap, so the duration of the video is the sum of its clips (D2 no longer applies) and a transition never changes it. The 25% limit of D3 has no object: the limits are the free space of the clip. `transition_max_fraction` is kept in the configuration, ignored, so existing files load.
- **Schema 5.** A v1–v4 dissolve of `d` seconds becomes a `fade_out` at the end of the clip before and a `fade_in` at the start of the clip, `d/2` each, with the `origin` of the dissolve, shortened to the free space of each clip and dropped below 0.2 s. The migrated video is longer; the plan's duration and timestamps are computed again and a warning says so once.
- **The planner** writes hard cuts between clips; the first clip keeps its fade in, the last its fade out, and around the Closing the previous clip gets a `fade_out` and the first Closing clip a `fade_in`, `closing_dissolve_seconds / 2` each.
- **Interface.** The library lists From colour, To colour and Dip. A fade is removed with its button, the Delete key or Undo; there is no "Hard cut" item in the library.

**D17 — The colour of a fade.** Added at the user's request, who wanted as many transitions as possible, loaded from FFmpeg. Inside one clip FFmpeg has a single transition filter, `fade`, whose extra option is the colour; the others (`xfade`) blend two clips and would bring the overlap back (D16). Decided:
- **Fade in, fade out and dip through any colour of FFmpeg's own list** (`ffmpeg -colors`, about 140 names). `xfade` stays out.
- **`Effect.color`**, optional, black by default and written to the plan only when it is not black, so existing plans and the planner's output do not change. **The schema stays 5**: an earlier version rejects a coloured effect (unknown key) instead of rendering it black.
- **Trust boundary.** The value goes into a filter graph, so the loader accepts only a name (`[A-Za-z]+`) or `#RRGGBB`. The editor server also checks, on save, that a name is in FFmpeg's list (without case; `#RRGGBB` always passes): `invalid_plan` with the path of the field. The CLI does not have the list and leaves an unknown name to FFmpeg.
- **The list** is read once per server start with `ffmpeg -colors`; if that fails it is Black and White, with a warning in the log.
- **Interface.** The library names are by kind ("From colour", "To colour", "Dip through a colour"). The colour chosen in the Transitions tab applies to the transitions added with a drag, the buttons of a clip or "Apply"; a transition that moves keeps its colour; changing it in the Detail panel is one step of the history. The block on the timeline carries a band of its colour and its name in the label. Not done: a free colour picker, and coloured transitions written by the planner (it keeps black).

**D18 — Moments and clips on the video bar.** Added at the user's request: the bar drew a clip with the range of the plan and the other moments with the range of the analysis, so boxes overlapped. Decided:
- **Moments are derived by the interface** from the analysis segments and the plan; the analysis, `candidates.json` and the planner do not change.
- Touching segments that passed the filters form one moment. With several clips in it, it splits: each part ends where its clip ends, the last takes the rest. A moment holds at most one clip.
- **The clip wins**: it is part of a moment even over a discarded or deleted part; grey is drawn only outside clips.
- **Score, description and thumbnail** of a moment are those of its best segment; a new clip takes those of the segment under the point where it is added.
- **A clip added over a deleted part** is shown, and the deletion stays: without the clip the part is deleted again.
- **"Delete"** removes the whole moment; "Remove from the timeline" only the clip. **Joining** two clips excludes nothing.
- Known limits: regenerating the plan still drops a whole analysis segment that a deletion touches; the first preview of a long moment waits for FFmpeg.

## 17. Changes to SPEC.md and CLAUDE.md

Items 1–9 were applied to `SPEC.md` on 2026-11-14; item 10 (`CLAUDE.md`) is applied at the start of U3 and U4.

1. "Structure": `plan_rules` in `planning/` (on top of `transitions`); `editor/` subpackage with `server`, `projects`, `jobs`, `catalog`, `media` and `static/` (bundle copied at build time); `frontend/` with the React and TypeScript sources.
2. "Docker image and Docker Compose": Node build stage of the frontend; `editor` and `nginx` services, `ui-dev` in the `dev` profile without network, `frontend` network, port only on `127.0.0.1`, `app` in the `cli` profile (D13), `frontend/dist/` and `frontend/node_modules/` in `.dockerignore`, rows of the "Same commands" table (start the editor, SSH tunnel), new checks in "Docker tests".
3. "Headless execution": editor through an SSH tunnel; the server never opens a browser.
4. "CLI": `serve` subcommand; `music_dir` and `--music` relative to it; preview report in `render_report_preview.json`; backup and `excluded` carried over when the plan is regenerated; `candidates.json` after every analysis.
5. Pipeline 7 ("Edit plan"): `schema_version: 2` with `id`, `origin`, `duration_origin`, `effects`, `excluded`, `music`; migration from v1.
6. Pipeline 8 ("Transitions"): decisions D1–D4; fades from and to black as effects.
7. Pipeline 9 ("Music"): several tracks, parts and `offset` (D6).
8. "Stack": React and TypeScript, esbuild, `tsc` (D7); Node only in the build stage and in `ui-dev` (D11); interface in Italian with one catalog per language (D10).
9. "Development plan": steps U1–U8 after Milestone 1, their rows in "Sections to read for each step" and their single branch in "How to work"; Milestone 4 replaced by a reference to this document; Milestone 3 adds the "Video audio" lane (D5).
10. `CLAUDE.md`, from U3: the command to start the editor (`docker compose up -d editor nginx`) and the reminder not to open `<project>/ui/` and `candidates.json` generated from real media. From U4: the frontend commands (`docker compose run --rm -T ui-dev npm run check` and `… npm test`), `docker compose build editor` after a frontend change, and the Italian values of the language catalogs as the only exception to "everything in English".
11. U8 (D15): "Constraints" and "Headless execution" name the launcher and its host requirement (Google Chrome, only for the window); "Docker image and Docker Compose" adds `launcher-build` and `VM_IMAGE`.
12. D16: "Transitions" (section 8 of `SPEC.md`) describes fades and hard cuts inside one clip, the `xfade` filter leaves the list of the doctor, and the schema is 5.
13. D17: "Transitions" (section 8 of `SPEC.md`) adds the colour of a fade; the schema stays 5.
