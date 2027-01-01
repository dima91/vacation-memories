# Contributing

Bug reports, ideas and pull requests are welcome. This page says how to set up the project, what to run before a pull
request and the few rules that matter most here.

## Before you start

- **Never attach personal photos**, or files made from them (thumbnails, previews, `edit_plan.json`, `candidates.json`,
  logs of a real vacation), to an issue, a pull request or a test. Reproduce the problem on synthetic media.
- For a security problem do not open an issue: see [Security](SECURITY.md).
- For a large change, open an issue first, so that we agree on the approach before you write it.

A good bug report has the version (`docker compose run --rm -T app --version`, or `--version` of the launcher), the output
of `docker compose run --rm -T app doctor`, the command, and what you expected.

## Set up

You need Linux, Docker with the Compose plugin, and git. Python, Node and FFmpeg are only in the images: do not install
them on your machine for this project.

```sh
git clone https://github.com/dima91/vacation-memories.git
cd vacation-memories
cp .env.example .env                                # then set HOST_UID and HOST_GID (id -u, id -g)
mkdir -p dev-media music work
docker volume create vacation-ollama-models
docker compose --profile dev build                  # the images for the tests and the interface
docker compose run --rm -T dev python -m vacation_memories.evaluate.synthetic_media dev-media/vacation --vacation
```

On a machine without `/dev/dri`, remove `:compose.intel-gpu.yaml` from `COMPOSE_FILE` in `.env`. Keep `MEDIA_DIR` at
`./dev-media`: development uses synthetic media only.

## The edit and test loop

`dev` and `ui-dev` see your files at once. `app` and `editor` hold a copy of the code, so rebuild them to try a change.

| You changed | Run | To try it |
| --- | --- | --- |
| Python code | `docker compose run --rm -T dev pytest` | `docker compose build app`, then `docker compose run --rm -T app …` |
| The interface (`frontend/`) | `docker compose run --rm -T ui-dev npm run check` and `… npm test` | `docker compose build editor`, then `docker compose up -d editor nginx` |
| The API, or how the page behaves | the [browser tests](docs/development/testing.md#browser-tests) too | the same |
| `Dockerfile`, compose files, `docker/` | `scripts/test-docker.sh` | |
| The documentation | `docker compose run --rm -T dev pytest tests/test_docs.py` and `docker compose run --rm -T docs` | open `site/index.html` |

One test file or one test: `docker compose run --rm -T dev pytest tests/test_cli.py -k duration`. Everything in one go:
`scripts/test-all.sh`. The details are in [Testing](docs/development/testing.md), and
[Architecture](docs/architecture.md#where-to-change-what) says which files a change usually touches.

## Rules for the code

- Everything in the repository is in English: code, comments, documentation, commits. The only exception is the
  values of the language catalogs (`frontend/src/i18n/`).
- A new behavior, and a fixed bug, comes with a test. Tests use synthetic media and need no network.
- Nothing may need a display or an interactive terminal, write in the media folder, or contact anything but Ollama.
- A new dependency needs a concrete reason, a pinned version and a license compatible with MIT.
- A change that breaks [what stays compatible](docs/reference/stability.md) waits for the next major version.

## Documentation

Change the documentation in the same pull request as the code. Each fact has one home, and the other pages link to it:

| You changed | Update |
| --- | --- |
| An option or an exit code | [the CLI reference](docs/reference/cli.md) |
| A configuration key or a variable of `.env` | [Configuration](docs/reference/configuration.md) |
| An endpoint or an error code of the editor | [the API](docs/reference/api.md) |
| The fields of `edit_plan.json` | [the edit plan](docs/reference/edit-plan.md) |
| What a user sees or does | the guide in `docs/guides/`, and a line under `[Unreleased]` in [the changelog](CHANGELOG.md) |

`tests/test_docs.py` fails when an option, a key, an endpoint or an error code is missing from its page, or when a link is
broken. A new page also goes in the [index](docs/README.md) and in the menu of the site (`nav` in `mkdocs.yml`).

`docs/` is also the [documentation site](https://dima91.github.io/vacation-memories/), so a page in `docs/` links to a file
outside it with the full address, `https://github.com/dima91/vacation-memories/blob/main/…`.

## Branches, commits and pull requests

- Start from `develop`, on a branch named `feature/<topic>` or `bugfix/<topic>`, and open the pull request towards
  `develop`. `main` holds the releases.
- Commit messages are `<type>(<scope>): <subject>`, for example `fix(analysis): localize Android clip times`. The type is
  one of `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`, `perf`. The subject is in the imperative, at most
  50 characters, without a final period. If the change needs an explanation, add a body wrapped at 72 characters.
- One logical change for each commit.
- The pull request says what changes, why, and what you ran. The CI runs the tests again, with the container tests.

Your contribution is released under the [MIT license](LICENSE) of the project. How a version is published is in
[Releasing](docs/development/releasing.md).
