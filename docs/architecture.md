# Architecture

Vacation Memories is a Python command-line program, with a web editor on top of it. Everything runs in Docker containers
on one machine. This page gives the whole picture; the reasons behind the choices are in the
[specification](specs/SPEC.md) and in the [specification of the editor](specs/UI-SPEC.md).

## The containers

```mermaid
flowchart LR
    browser["Browser<br/>(your PC)"]
    subgraph docker["Docker"]
        nginx["nginx<br/>reverse proxy"]
        editor["editor<br/>HTTP server and jobs"]
        app["app<br/>command line"]
        ollama["ollama<br/>vision model"]
    end
    media[("MEDIA_DIR, MUSIC_DIR<br/>read-only")]
    work[("WORK_DIR")]
    internet(("Internet"))

    browser -- "127.0.0.1:8080" --> nginx
    nginx --> editor
    editor --> ollama
    app --> ollama
    ollama -- "model download only" --> internet
    media --> editor
    media --> app
    editor <--> work
    app <--> work
```

`app` and `editor` are the same image with a different command. They are only on `backend`, an internal network without a
route to the Internet. `nginx` is also on `frontend`, because an internal network cannot publish a port, and `ollama` is
also on `egress`, to download the model. All the services are in [Docker](reference/docker.md).

## From the photos to the video

```mermaid
flowchart TD
    media["Photos and clips"] --> scan["Scanning and metadata<br/>dates, sizes, rotation"]
    scan --> technical["Technical analysis<br/>scenes, sharpness, exposure, hashes, sound"]
    technical --> filter["Left out: poor shots<br/>and near duplicates"]
    filter --> ai["Vision model (optional)<br/>value, category, moment type"]
    ai --> rank["Ranking<br/>technical and narrative score"]
    rank --> plan["Planner<br/>sections, variety, durations"]
    plan --> planfile[/"edit_plan.json"/]
    planfile <--> editing["You: the editor,<br/>or a text editor"]
    planfile --> segments["Rendering, phase A<br/>one normalized segment for each clip"]
    segments --> assembly["Rendering, phase B<br/>transitions, sound, music"]
    assembly --> checks["Checks with FFprobe"]
    checks --> video[/"The video and render_report.json"/]
    technical <--> cache[("cache.sqlite3")]
    ai <--> cache
    rank --> candidates[/"candidates.json<br/>(the catalog of the editor)"/]
```

The plan divides the work in two. Before it, the program decides what to show; after it, the renderer only does what the
plan says. So you can change the plan, or render it on another machine, without analyzing anything again. What each step
does, for a user, is in [How the video is built](guides/how-the-video-is-built.md).

## Five ideas that explain the code

1. **The editor runs the command line.** An analysis, a preview and an export are child processes,
   `python -m vacation_memories …`, on the same files. There is no second implementation, and a project can go from one
   to the other. The server takes no lock and only reads `status.json`.
2. **The editing rules live in one place**, `planning/plan_rules.py`. The server sends the limits of every clip next to the
   plan, so the page can react while you drag, and checks the whole plan again on every save. The page never decides.
3. **One working folder for each project, with one process at a time.** A lock (`.lock`) protects it: a second run exits
   with code 5. The cache, the plan and the state of a run are all in there.
4. **Any run can be interrupted.** State files are written to a temporary file and then renamed, the video gets its final
   name only after the checks, and the analysis and the segments are reused. A signal stops the children in an orderly
   way, and `--resume` goes on from there.
5. **The vision model is optional, and never skipped in silence.** Without it the technical scores decide. With
   `--require-ai`, the default of the compose files, a missing model is an error (code 4) instead of a worse video.

## Where to change what

Paths are inside `vacation_memories/`, unless they start with `frontend/`, `tests/`, `docs/` or `docker/`.

| To add or change | Touch |
| --- | --- |
| A command-line option | `cli.py` (the parser), `core/config.py` (`Settings`, `_PARSERS`, `_DEFAULTS`), and `RunParams` in `pipeline.py` if it changes the result, so that `--resume` compares it |
| A weight or threshold of the selection | `planning/selection_config.py` (value and `validate`), then `planning/scene_ranker.py` (scores) or `planning/edit_planner.py` (choice and durations) |
| What the technical analysis measures | `analysis/quality_analyzer.py` and `analysis/technical_analysis.py`; the parameters are in the keys of the cache, so old answers are not reused |
| The question to the vision model | `ai/vision_schema.py` (prompt, JSON schema, validation) |
| A transition or its limits | `planning/edit_plan.py` (the type), `planning/plan_rules.py` (limits), `rendering/effects.py` and `rendering/render_filters.py` (FFmpeg), `editor/catalog.py` (the library), `frontend/src/lib/effectEdit.ts` |
| A field of the plan | `planning/edit_plan.py` (loading, writing, and a migration with a new `SCHEMA_VERSION`), `frontend/src/api/types.ts`, the fixtures |
| An endpoint of the editor | `editor/server.py` (`@route` and a method of `EditorApp`), `frontend/src/api/client.ts` and `types.ts`, the fixtures |
| A setting of a project | `editor/projects.py` (`DEFAULT_SETTINGS`, `_REQUIRES`), `editor/jobs.py` (the option for the CLI), `frontend/src/screens/SettingsScreen.tsx` |
| A text of the interface | `frontend/src/i18n/it.ts` |

The documentation to update with each of them is in [Contributing](https://github.com/dima91/vacation-memories/blob/main/CONTRIBUTING.md#documentation).

## Code layout

The package `vacation_memories/` keeps the entry points at the top (`__main__`, `cli`, `pipeline`) and groups the
other modules by role:

| Subpackage | Contents |
| --- | --- |
| `core/` | configuration, `doctor`, runtime profile, FFmpeg runner and orderly shutdown, workdir lock and `status.json`, atomic writes, logging, exit codes |
| `analysis/` | scanning, metadata, probing, scenes, frame sampling, technical quality, duplicates, classifier of the sound of the clips, analysis cache; `runner` runs the whole analysis of a folder |
| `ai/` | Ollama client, vision prompt and schema, vision analyzer, `bench vision` |
| `planning/` | selection weights, ranking, narrative planner, edit plan, transitions, `--duration`/`--resolution`/`--aspect`, estimates |
| `rendering/` | segments (phase A), assembly (phase B), effects and sound of the clips, music, filters, encoders, checks of the output |
| `editor/` | the `serve` subcommand: HTTP server and API, projects, jobs, catalog, report of the analysis, thumbnails, waveforms and per-clip previews, and `static/` (the built interface: it exists only in the image) |
| `evaluate/` | the `evaluate` subcommand and the synthetic media generator (`synthetic_media`) |

The tests stay flat in `tests/`, one `test_<module>.py` per module. The sources of the interface are in `frontend/`,
and the JSON fixtures that its tests and the server's share are in `tests/fixtures/editor/` (regenerate them after a
deliberate change of the API with `docker compose run --rm -T dev python tests/test_editor_fixtures.py --write`).

## The interface (`frontend/`)

React and TypeScript, bundled with esbuild and type-checked with `tsc` (strict). The plan and API types are in
`frontend/src/api/types.ts`; the texts are in a catalog per language (`frontend/src/i18n/it.ts` is the reference, the
values are Italian and everything else is English); the fonts (IBM Plex Sans, IBM Plex Mono and Bricolage Grotesque, all
under the SIL Open Font License) are bundled, and the page makes no request outside the editor. The versions and
licenses of the dependencies are in `frontend/THIRD-PARTY.md`.

Node is only in the build stage and in `ui-dev`, never in the image that runs. The bundle (`frontend/dist/`) is not committed. How to check and test it: [Testing](development/testing.md#tests-of-the-interface).
