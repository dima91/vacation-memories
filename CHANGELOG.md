# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0-rc1] - 2027-01-01

### Fixed

- Android clips are no longer placed 1 or 2 hours away (or on the day before) from the photos taken at the
  same moment: their date is UTC and is now converted to local time.
- Stopping an analysis no longer waits up to 60 s when a clip blocks `ffprobe`.
- Editor: the preview of a new plan no longer fails to start, now and then, because two
  requests at the same time found the project busy.
- The temporary files of a render that was killed are removed by the next render.
- The working folder no longer keeps every segment ever made: after a successful export only
  those of that video and of the last preview are left.
- Editor: the previews of single clips and stretches are deleted when the editor starts, and
  made again when asked for.

### Added

- A warning when the plan uses the compressed structure (short duration or too few usable clips),
  with the cause, in the log, in `--dry-run` and among the editor's warnings.
- Structure "chronological with intro and closing" (`--structure chronological-bookends`,
  "Cronologica con intro e chiusura" in the editor): the best-of opening, one chronological body
  instead of the three stretches, and the calm closing.
- AI: the vision model can look at more than one frame of each video segment and merge the
  answers into one judgement. Set `ai_samples_per_segment` in `[selection]` (default 1),
  `--ai-samples-per-segment`, or "Fotogrammi per momento video" in a project's advanced
  settings. Photos are unchanged, and `--ai-frames` still counts photos and segments.
  More frames take longer; with a time budget, fewer candidates may be analyzed.
- A page that says what stays compatible in every 1.x version, and what may change: `docs/reference/stability.md`.

### Changed

- The preview is much quicker to update: only the clips that changed are encoded again, and the video
  is joined without encoding it a second time.
- The zoom of a photo no longer depends on its place in the video, so moving or removing a clip does
  not encode the photos after it again. Two photos in a row may now zoom the same way.
- The documentation is now in `docs/`, with an index: the README is a short introduction. New pages: a tutorial, the
  architecture, the complete reference of options, configuration, plan and API, and how to contribute. The same
  pages are on <https://dima91.github.io/vacation-memories/>, with search.

### Removed

- The configuration keys `cache_memory_mb` and `transition_max_fraction`, which had no effect.
- The name `closing_dissolve_seconds`, in `[selection]`: the key is now `closing_fade_seconds`.

### Upgrade notes

- A configuration file with one of the three names above stops the program with code 2: delete the first two and rename
  the third. A `VACATION_MEMORIES_…` variable left for the first two is ignored.
- `evaluate report` shows the cycles made with an earlier version as made with another configuration.
- Update the image together with `docker/compose.toml`: an older image rejects the new key.
- A run interrupted with an earlier version cannot be continued with `--resume`.

## [0.5.0] - 2026-12-28

### Added

- Editor: the analysis report. After an analysis the progress screen leads to it, and the top bar reopens it later. It lists
  the problems first, each with what happened, what it means and what to do (unreadable files and why, files with no
  candidates, AI frames that failed or were skipped, dates taken from the file time, a stale analysis), then the time per
  phase, the discards, the quality distribution, the AI coverage, the audio, the dates, the formats and a table of every file.
- Analysis: `candidates.json` version 3 records the time of every phase, the files that were skipped with the reason (`issues`),
  how much came from the cache, the format and date source of every file, the quality measures of every candidate and what
  became of the AI frame of every eligible candidate. The editor serves it as `GET /projects/{p}/report`.
- Editor: the report button, in the top bar and at the end of an analysis, warns when the analysis has problems that a new
  run may solve, with the reasons in its tooltip, and the report offers to regenerate the plan. It says when the last run
  got no new answer from the model.
- Editor: "Completa l'analisi" in the report tries again only what is missing (files that could not be read, AI frames
  without an answer) and leaves the plan alone. The report then says that the plan is still the old one.
- Analysis: a frame the vision model did not answer in time (`model_timeout`) is told apart from one without a usable
  answer, and the report says what to do. `--ai-timeout`, and "Tempo massimo per fotogramma" in the advanced settings of
  the editor, set the seconds allowed for one frame.
- Editor: a scissors button on the timeline turns on the cut mode; a click on a video clip cuts it in two at the pointer
  (on the grid of a tenth of a second, each half at least the minimum moment length). The halves touch, so the seam
  marker can join them again. The fade in and the dips stay with their half, the fade out goes to the second, and the
  sound is cut in two with no fade at the cut. Esc or the button leaves the mode.
- Editor: the marker that joins two touching moments also appears on the bar of the video in the Videos tab.
- Editor: opened by the launcher, it has an "Esci" button that asks first and then closes the application, also when the
  launcher uses the default browser.
- Editor: the Delete key deletes the dashed or grey part selected on the bar of a video, like "Elimina il momento". On a
  clip it still only takes it out of the timeline.

### Changed

- Launcher: the folder for the projects and videos must be new, empty or already used by the application; the home folder
  and a folder inside the one of the vacations are refused. If yours is one of these, the setup page opens again at the
  next start: choose another folder and move `projects/` into it to find your projects again.
- A new plan always leaves a copy of the one it replaces in `plan_history/`, which now keeps the last 30 copies.
- Editor: a new project starts at 1440p instead of 1080p. Saved projects keep their resolution, and the CLI default is
  still 1080p. The export takes longer with the software encoder, and 1080p sources are scaled up.
- Editor: a new project starts with hardware acceleration `auto` instead of `none` (the CLI default is still `none`). The
  Docker images have no access to a GPU for encoding, so the encoder stays software.
- Analysis: a new run asks the vision model for the frames that failed least first, so a few frames that always fail no longer
  stop the AI at every run before the others get their turn. Existing caches are kept.
- Editor: the bar of a video never shows overlapping boxes. It shows moments (what passed the analysis, dashed) that hold
  at most one clip each, with their real width, and scrolls on long videos.
- Editor: a click on a dashed moment plays its preview from that point and adds about six seconds around it; "Aggiungi i
  momenti" and dragging a moment add about six seconds instead of the whole analysis segment.
- Editor: "Elimina" takes out the whole moment and nothing of its neighbours; joining two clips no longer deletes the
  moments they came from.
- Launcher: on close it checks that every container is stopped before it exits and tries once more if one is not. A
  dialog in the window shows the containers stopping, instead of desktop notices; after you close the window a small one
  takes its place until they are all stopped. A failed start is reported in the window only.

### Fixed

- Security, editor: a web page of another site could hide a request in the body of a refused one, and the editor served
  it: it could create projects, start jobs or replace a plan. A body that was not read is now dropped with its connection.
- Launcher: `--uninstall --remove-work-data` could delete files of yours called like those of the application (`projects`,
  `tmp`, `.cache`), for example with the home folder as work folder. Now it deletes in `projects/` only the
  projects of the application, and nothing else at all in the home folder.
- Launcher: with the work folder inside the folder of the vacations, exported videos and previews could be taken for clips.
- A plan with only a new order, clips taken out or a sound turned off was replaced without a copy.
- The render failed, after encoding every clip, when no part of the music was left inside its track (for example a file
  replaced by a shorter one). The video now has no music, with a warning.
- Launcher: closing the window while the containers were starting could leave some of them running.
- Editor: the preview of a long video no longer keeps the previews of the other clips waiting.
- Editor: a free gap of a video just over one second long takes a moment; some were refused.
- Editor: the settings screen has "Cambia cartella", so a folder chosen by mistake can be changed before its analysis.

## [0.4.0] - 2026-12-24

### Added

- Launcher: the setup page has a folder browser to choose the media and work folders, with easier navigation.
- Launcher: Ollama appears in the start grid, and the start waits for the model download.
- `scripts/test-all.sh` runs every test (`--only <step>` runs one step).
- Transitions through any colour of FFmpeg's list (`ffmpeg -colors`): a fade in, a fade out or a dip can fade through
  `white`, `navy`, `#RRGGBB`… instead of black. An effect has an optional `color`, left out of the plan when it is black,
  so existing plans do not change; the schema stays 5, and earlier versions refuse a coloured effect. The editor lists
  the colours in a searchable list in the Transitions tab (the colour of the transitions added next) and in the Detail
  panel of a transition (its own colour), checks the name when a plan is saved, and shows the colour on the timeline.
  There is no transition that blends two clips.

### Changed

- Editor: the transitions of the library are named by kind ("Da colore", "A colore", "Passaggio per un colore"), since
  they are not always black.
- Transitions live inside one clip: the cross-dissolve is gone. A change between two clips is a fade out followed by a
  fade in, or a hard cut. Clips never overlap, so lengthening a transition never touches the next clip and the video
  lasts the sum of its clips. Edit plan `schema_version: 5`: a dissolve in an older plan becomes a fade out and a fade in
  of half its length each, and the video gets longer by the length of its dissolves. **Earlier versions do not read a
  schema 5 plan.**
- The planner writes hard cuts between clips; around the Closing it writes a fade out and a fade in.
- The `transition_max_fraction` setting is still accepted but ignored.
- Editor: the "Hard cut" item is gone from the transitions library; a fade is removed with its button, the Delete key or
  Undo.
- CI: the `tests` job runs `scripts/test-all.sh` split into parallel units.

### Fixed

- Editor: the preview video URL is versioned, so a new render is not hidden by the browser cache.

## [0.3.0] - 2026-12-21

### Added

- The sound of the video clips is analyzed with a local classifier (YAMNet, in the images): clips with speech, laughter,
  cheering or live music rank higher and are not discarded for their picture alone. `--no-audio-analysis` and the editor's
  setting turn it off.
- Edit plan `schema_version: 4`: a video clip may have `audio`, the stretch of its own sound that is heard, with
  `volume`, `fade_in` and `fade_out`, written by the planner where the sound is interesting. A schema 2 plan is read as it
  is, and a schema 3 plan of a development version is converted when read. **Earlier versions do not read a schema 4
  plan.**
- The render and the full preview play that sound, following dissolves and fades, with the music lowered under it. The
  report has a `clip_audio` block.
- Editor: a "Video audio" lane shows the sound of every video clip. Its volume, fades and heard stretch are edited apart
  from the picture, and it moves with its clip. The preview of a single clip plays it.
- Editor: Ctrl+wheel (or a trackpad pinch) over the timeline zooms it around the pointer, instead of zooming the page.
- Editor: two consecutive moments of one video whose edges touch can be merged into one clip ("Merge with the next" in
  the detail panel). The two moments are deleted for good, and a transition on the seam is dropped with a notice and Undo.
- Editor: the notice about the unavailable AI says why (model missing or Ollama not running) and, on the first start,
  asks to wait for the download.
- Launcher: `--uninstall` removes the configuration, the extracted files, the menu entry and the containers, and with
  `--remove-images`, `--remove-models`, `--remove-work-data` or `--all` also the images, the AI models and the projects
  of the work folder.
- `scripts/build.sh` builds the image and the launcher, on a PC and in CI. `--push`, `--skip-image` and
  `--skip-launcher` choose the steps; `--clean-by-ns` and `--clean-by-version` remove local image tags.

### Changed

- The default AI time budget is 3000 s instead of 600 s, so that a slow machine analyzes more candidates. Projects
  already saved in the editor keep their value.
- Editor: a deleted moment is no longer listed, not even dimmed, and cannot be restored. It stays in `excluded`, so the
  planner never picks it again. Hidden photos are unchanged.

## [0.2.0] - 2026-11-15

### Added

- The interactive editor, a local web page served by the new `serve` subcommand behind an `nginx` proxy
  (`docker compose up -d editor nginx`, `http://127.0.0.1:8080`). The interface is in Italian, in React and TypeScript
  (`frontend/`), and the page makes no request outside the editor.
    - Projects: every folder under `MEDIA_DIR` gets its own working folder, with settings, analysis and plan job with
    progress and stop, and a resumable job after the editor stops.
    - Editing: add, reorder and remove clips, photo durations, trims of the moments, hide photos and delete moments (the
    planner never chooses them again), undo and redo, saving with a revision and a conflict dialog, and regenerating the
    plan with a copy in `plan_history/`.
    - Transitions and music: a library of transitions applied by drag or by buttons, several music tracks cut into parts
    with mute, fades and a shift against the video.
    - Preview and export: the preview of the whole video after every plan, an "outdated" mark, per-clip previews, and
    "Export video" with a name, progress, stop, download and error states.
    - Browser tests with Playwright (`e2e` service) on a synthetic vacation.
- Edit plan `schema_version: 2`: a stable `id` and an `origin` for every clip, `effects` (`fade_in`, `fade_out`,
  `dissolve`, `dip`), `excluded` moments and a `music` block. A schema 1 plan is still read and rendered. `--music` and
  the tracks of the plan are relative to `music_dir`, and `--preview` writes `render_report_preview.json`.
- `candidates.json`, written after every analysis, with every candidate, its scores and the reason it was left out.
- A full run or `--dry-run` over a plan with edits made by hand first copies it into `plan_history/` and keeps its
  excluded moments out of the new plan.
- Single-file launcher (`dist/vacation-memories`, built with PyInstaller by the `launcher-build` service): a Google Chrome
  `--app` window asks the folders on the first start, pulls the image from Docker Hub, starts the editor and stops the
  containers when the window is closed. `--install-desktop` adds the applications menu entry, `--reconfigure` asks
  the folders again, `--stop` stops it. Without Chrome it opens the default browser with `xdg-open` and waits for `--stop`.
- `VM_IMAGE` variable: image of `app` and `editor` (default `vacation-memories:local`).
- CI: on a release tag `vX.Y.Z`, once the tests pass, the `publish-image` job pushes the `runtime` image to Docker Hub as
  `<IMAGE_NAME>:X.Y.Z` (plus `latest` for a final version). `IMAGE_NAME` is a repository variable; the login uses the
  secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`.
- CI: the `release` job then builds the launcher and creates the GitHub release with it
  (`vacation-memories-X.Y.Z-linux-x86_64` and its `.sha256`). The notes are the `## [X.Y.Z]` section of this file; a tag
  without it is refused before anything is published.

## [0.1.0] - 2026-11-13

First release.

### Added

- Scanning of a media folder (JPEG, PNG, HEIC/HEIF, MP4, MOV, MKV) with metadata extraction, capture dates with a
  documented fallback, and grouping by day independent of the server time zone.
- Analysis of every shot: scene detection, frame sampling, technical quality (blur, exposure, motion), perceptual
  duplicate detection, and a persistent cache so a second run only redoes selection, plan and rendering.
- Optional local vision analysis through Ollama (default model `qwen3-vl:4b-instruct-q4_K_M`) with a time budget,
  `--no-ai` and `--require-ai`, and the `bench vision` subcommand.
- Selection and ranking of scenes, and a soft narrative structure (opening, beginning, development, finale,
  closing) or a purely chronological one, for any target `--duration`.
- A validated `edit_plan.json` that can be edited by hand and rendered again with `--render-only`.
- Rendering with FFmpeg: dissolves and cuts, every resolution and aspect ratio (`--resolution`, `--aspect`),
  background music with fades and loops, quick `--preview`, parallel jobs, and checked, atomically written output.
- Headless operation: workdir lock, `status.json`, orderly shutdown on SIGINT/SIGTERM/SIGHUP, `--resume`, structured
  logs, and the `doctor` subcommand.
- The `evaluate` subcommand: a synthetic evaluation with known truth, and a blind review page to compare edits of a
  real vacation.
- Docker-only setup: a multi-stage image (`dev` and a minimal, non-root `runtime`), a hardened `app` service, Ollama
  on an internal network, optional Intel GPU and SELinux overrides, and the image version in its label.
- `scripts/test-docker.sh`, which tests the images, the compose files and a full job on synthetic media.
- A GitHub Actions workflow that runs the tests on every push and pull request, and the container tests on pull
  requests and version tags.

### Known limits

See "Known limits" in the README: duplicates are perceptual only, places are not known, and the scores are tuned on synthetic media only.

- [0.1.0]: https://github.com/dima91/vacation-memories/releases/tag/v0.1.0
- [0.2.0]: https://github.com/dima91/vacation-memories/releases/tag/v0.2.0