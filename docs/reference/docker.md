# Docker

Docker is the only way to run the program, on the development PC and on the server. A single `compose.yaml`
serves both; only `.env` changes.

| File | Purpose |
| --- | --- |
| `compose.yaml` | the services `editor`, `nginx`, `ollama`, `ollama-pull`, `app` (profile `cli`), `dev`, `ui-dev`, `e2e`, `launcher-build` and `docs` (profile `dev`) |
| `compose.intel-gpu.yaml` | gives `ollama` the Intel GPU (`/dev/dri`, `OLLAMA_IGPU_ENABLE=1`) |
| `compose.selinux.yaml` | `label=disable` for `app`, `dev` and `editor` |
| `compose.test.yaml` | for `scripts/test-docker.sh` only: a simulated Ollama, no model downloaded |
| `docker/compose.toml` | the configuration of `app` and `editor` (`/media`, `/work`, the Ollama URL, `require_ai`) |
| `docker/nginx.conf` | the configuration of `nginx`, the reverse proxy of the editor |

## Services and networks

- `app` is the `runtime` image: Python, FFmpeg and the code, nothing else. It has no compilers, package manager,
  tests, fixtures, `.git`, `.env` or media. The entrypoint is `python -m vacation_memories`, so the arguments of
  `docker compose run app` are those of the CLI. The code is copied in the image: after every change run
  `docker compose build app` (or `editor`: it is the same image).
- `app` is in the `cli` profile, so a bare `docker compose up` does not start a full job on `MEDIA_DIR`;
  `docker compose run app …` still works, because naming a service enables its profile.
- `editor` is the same image with the `serve` command (see [Editor](../guides/editor.md)); `nginx` is the reverse proxy in front of it.
- `ollama` serves the vision model; the models are in the external volume `vacation-ollama-models`. `ollama-pull`
  downloads the model only when it is missing, then exits.
- `dev` is the `dev` image with the repository mounted at `/src`, for the tests. It never mounts `MEDIA_DIR`.
- `ui-dev` is the Node image of the interface with the repository mounted, for `npm run check` and `npm test`. Like
  `dev` it never mounts `MEDIA_DIR`, and it has no network at all (`network_mode: none`).
- `e2e` is Playwright with Chromium, for the browser tests of the editor. It shares the network of `nginx` (so the page is
  `http://localhost:8080`), has no network of its own and no media; the screenshots of a failure are in
  `frontend/e2e/results/`.
- `launcher-build` is the PyInstaller image that builds the launcher into `./dist`. Like `ui-dev` it has the repository
  mounted, no network and no media.
- `docs` is the Zensical image that builds the documentation site (`mkdocs.yml`) into `./site`. Like `launcher-build` it
  has the repository mounted, no network and no media.
- `app`, `editor` and `dev` sit only on the internal network `backend`, which has no route to the Internet: they
  reach Ollama and nothing else. Only `ollama` is also on `egress`, to download models. `nginx` is on `backend` and on
  `frontend`, an ordinary network with nothing else on it (an internal network cannot publish a port). The only
  published port is `127.0.0.1:8080`, of `nginx`.

`app` and `editor` run as `HOST_UID:HOST_GID` (the files in `WORK_DIR` are yours), with a read-only root filesystem, no
capabilities (`cap_drop: [ALL]`), `no-new-privileges`, `init: true` and 30 s to stop. The only writable folder is
`/work`; `/media` and `/music` are read-only. The image works with any UID: nothing is written outside `/work`.
There is no `--privileged` and no Docker socket anywhere.
