# Testing

Code and tests run only in containers, on synthetic media:

```sh
docker compose --profile dev build
docker compose run --rm -T dev pytest
docker compose run --rm -T ui-dev npm run check && docker compose run --rm -T ui-dev npm test   # the interface
docker compose run --rm -T dev python -m vacation_memories --input dev-media --no-ai --duration 30 --resolution 720p
scripts/test-docker.sh      # the production image and the compose files, see "Container tests" below
```

In the `dev` container there is no compose configuration: pass `--input`; the working folder is `./work`. Since
`OLLAMA_HOST` points to the `ollama` service there, use `--no-ai`, or start Ollama and add `--allow-remote-ollama`.

`scripts/test-all.sh` runs the suites one after the other: `pytest`, `interface`, `browser` and `docker`, plus `ollama`
with `--with-ollama`. `--skip-docker` leaves out the longest, and `--only STEP` runs just the steps it names.

## Tests of the interface

```sh
docker compose run --rm -T ui-dev npm run check   # tsc --noEmit
docker compose run --rm -T ui-dev npm test        # the tests of the interface
docker compose build editor                       # after a change of the interface: the bundle is built in the image
```

`ui-dev` has the repository mounted, no network and no media; its dependencies are in the image, so a change to
`frontend/package.json` needs `docker compose --profile dev build ui-dev`.

## Browser tests

The browser tests (Playwright, in `frontend/e2e/`) drive the editor in a real Chromium, on a synthetic vacation:

```sh
docker compose run --rm -T dev python frontend/e2e/make_media.py   # once: dev-media/e2e-vacation and dev-media/e2e-music
docker compose build editor                                         # the page under test is the one in the image
MUSIC_DIR=./dev-media/e2e-music docker compose run --rm -T e2e npm test   # starts editor and nginx; a few minutes
docker compose stop editor nginx
```

`MUSIC_DIR=./dev-media/e2e-music` gives the editor the two synthetic tracks the music tests use, instead of your own music
folder (the editor started that way keeps them until it is started again without the variable).

The `e2e` service shares the network of `nginx`, so the page is `http://localhost:8080` as in your browser. The tests
make their plan with the real analysis job (no AI), put it back before each test, and check both the page and the plan the
server saved; the screenshots of a failure are in `frontend/e2e/results/`. A change to `frontend/e2e/package.json` needs
`docker compose --profile dev build e2e`.

## Container tests

`scripts/test-docker.sh` tests the images and the compose files with the Docker CLI alone, on synthetic media. It
ignores `.env` and the environment of the shell: its folders are in `./.test-docker` (removed at the end), the
project has its own name, and Ollama is simulated by `compose.test.yaml`, so no model is needed and nothing of the
normal setup is touched. It needs Docker Compose 2.24.4 or later and a few minutes (the `pytest` check is the longest).
Before each check it prints its number, its name and how many are left, and after it the result and the seconds taken.
The image build shows its output as it runs; the other checks show theirs only when they fail.

```sh
scripts/test-docker.sh                 # all the checks
scripts/test-docker.sh -k 'cycle|stop' # only the checks whose name matches
scripts/test-docker.sh --keep          # keep ./.test-docker for inspection
```

It checks that:

- the images build and `pytest` passes in `dev`;
- `doctor --no-ai` exits with 0 without starting Ollama, with `libx264`, AAC and all the filters;
- the `runtime` image runs as non-root and holds no media, `.git`, `.env`, fixtures or non-headless OpenCV;
- a full job on synthetic media (with music, AI through the simulated Ollama) produces a video that passes the
  FFprobe checks, leaves the originals unchanged and writes nothing outside `/work`;
- `docker stop` during the rendering exits with 143 in less than 10 s, FFmpeg does not stay behind, and `--resume`
  completes;
- with `cpus: 1` and `mem_limit: 1g`, `runtime_profile.json` reports at most 1 core and 1 GiB;
- `dev` has no media folder, no Internet and reaches Ollama, and its files belong to you;
- `app` is hardened as above, reaches Ollama but not the Internet, and no port is published;
- the editor: only `nginx` publishes a port, only on `127.0.0.1:8080`; `editor` is only on `backend`, without Internet
  and without `depends_on` on Ollama, and serves the page through `nginx` with Ollama stopped, refusing a foreign `Host`
  or `Origin`; an analysis and plan job and a preview run through `nginx`; `docker stop` during a render exits with 143
  in less than 10 s and the same job then finishes; the page served through `nginx`, its script and its stylesheet have
  no external reference and its fonts are served; a bare `docker compose up` does not start `app` or `ui-dev`, and
  `docker compose run app` still works;
- `ui-dev` has no network and no media folder, its files belong to you, and `npm run check` and `npm test` pass;
- the compose files are valid: clear errors without `MEDIA_DIR` or `HOST_UID`, no folder created for a missing
  mount, the GPU only on `ollama` and only with the override, `OLLAMA_VULKAN` only when set, SELinux only on `app`,
  `dev` and `editor`.

## Tests with the real model

The `-m ollama` tests use the real model and synthetic images only. Start Ollama first:

```sh
docker compose up -d ollama
docker compose run --rm -T dev pytest -m ollama
```

They are skipped, with a message, when Ollama does not answer or the model is missing. They allow a frame the
model fails on, because of the instability described in [Troubleshooting](../troubleshooting.md); a run in which every frame fails is
still an error.
