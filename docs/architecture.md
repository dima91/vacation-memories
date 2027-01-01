# Architecture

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
