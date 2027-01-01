# Vacation Memories

Python application for Linux, fully local and run only in Docker containers (in development and on the server), that creates a memory video (configurable length, 5 minutes by default) from hundreds of photos and clips of a vacation: it selects the best moments, discards blurry and repeated scenes, orders them into a narrative with variety, and adds background music.

## Specification and workflow

- The specification is in `docs/specs/SPEC.md` (the one of the editor in `docs/specs/UI-SPEC.md`); the other documents are indexed in `docs/README.md`. Do not import them with `@`: they are too long.
- Before every step, read "How to work", "Privacy and development data" and "Constraints", plus the sections listed for that step in "Sections to read for each step" (inside "Development plan"). Do not read the rest.
- Run one step at a time, then stop and report (tested / run but not tested / not verified).

## Non-negotiable rules

- Synthetic media only: MEDIA_DIR stays ./dev-media. Do not open, list or read folders with real media or `eval/` folders from real evaluations.
- Do not use `docker run` (only `scripts/test-docker.sh` may), nor `-v`/`--volume`/`--mount` with folders outside the repository, nor sudo, `sudo docker`, `--privileged` or the Docker socket.
- On the host, use only git, the repository files and the Docker CLI. Do not install Python, packages or FFmpeg on the host and do not create virtual environments on the host.
- After Step 1, do not modify `.env`: new variables go in `.env.example` (with a default value in the compose file) and in the report.
- Everything must work without a display or an interactive terminal (section "Headless execution").
- The editor's projects (`<project>/ui/`, `candidates.json`, thumbnails, previews and plans) generated from real media are not opened or listed either; only those of the synthetic media in `./dev-media`.

## Commands

Code and tests run only in containers. Your shell has no terminal: always add `-T`.

- Build the images: `docker compose --profile dev build`
- Tests: `docker compose run --rm -T dev pytest`
- Tests with the real model (`-m ollama`): `docker compose up -d ollama`, then `docker compose run --rm -T dev pytest -m ollama`
- CLI trial (from Step 6, on the synthetic media in ./dev-media only): `docker compose build app`, then `docker compose run --rm -T app --duration 30 --output prova.mp4`
- Editor (from U3, `docs/specs/UI-SPEC.md`): `docker compose up -d editor nginx`, then `http://127.0.0.1:8080` (Ollama is not needed); after a change, `docker compose build editor`, as for `app`. `app` is in the `cli` profile.
- Interface (from U4, sources in `frontend/`): `docker compose run --rm -T ui-dev npm run check` and `docker compose run --rm -T ui-dev npm test`; `ui-dev` sees the repository immediately, but its dependencies are in the image (`docker compose --profile dev build ui-dev` after changing `frontend/package.json`). After a change of the interface, `docker compose build editor`: the bundle is built in the image. Nothing Node is installed on the host.
- Browser tests (from U5, Playwright in the `e2e` service, D14 of `UI-SPEC.md`; Chromium only in its image): `docker compose run --rm -T dev python frontend/e2e/make_media.py` once (synthetic vacation `dev-media/e2e-vacation`, synthetic tracks `dev-media/e2e-music`), then `MUSIC_DIR=./dev-media/e2e-music docker compose run --rm -T e2e npm test` (from U6 the music tests need the synthetic tracks `dev-media/e2e-music`, which `make_media.py` also writes, and the variable keeps the editor off the real music folder; it starts `editor` and `nginx`; `docker compose stop editor nginx` afterwards). `docker compose run --rm -T e2e npm run check` type-checks them; `docker compose --profile dev build e2e` after changing `frontend/e2e/package.json`. The screenshots of a failure go to `frontend/e2e/results/` (ignored by git): they show only synthetic media.
- Launcher (from U8, D15 of `UI-SPEC.md`): `docker compose --profile dev build launcher-build`, then `IMAGE_REPO=<namespace>/vacation-memories APP_VERSION=<X.Y.Z> docker compose run --rm -T launcher-build` writes `dist/vacation-memories`; its tests are in `tests/test_launcher.py` (`dev`). Do not start the launcher or open Chrome: the trial on the real PC is the user's. `launcher-build` has no network and no media.
- Release (the user's, see `docs/development/releasing.md`): a tag `vX.Y.Z` on `main` runs the tests and publishes the image and the launcher through CI. Do not tag, push, publish or call Docker Hub; propose the `CHANGELOG.md` entries and the `__version__` change instead.
- Documentation site: `docker compose run --rm -T docs` builds `docs/` into `./site` with Zensical and fails on a broken link (`docker compose --profile dev build docs` once). `.github/workflows/docs.yml` publishes it from `main`.
- The Italian values of the language catalogs (`frontend/src/i18n/*.ts`) are the only exception to "everything in English"; keys and code stay in English.
- `dev` sees the mounted repository immediately; `app` contains a copy of the code and must be rebuilt with `docker compose build app` after every change.
