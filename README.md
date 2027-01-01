# Vacation Memories

[![CI](https://github.com/dima91/vacation-memories/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dima91/vacation-memories/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/dima91/vacation-memories)](https://github.com/dima91/vacation-memories/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Turns the hundreds of photos and clips of a vacation into a short memory video with music. It leaves out the blurred,
dark and repeated shots, picks the best moments and puts them in order, as a story.

After a trip, most photos and clips are never looked at again, because sorting them takes days. This program does the
first cut for you, and lets you change it. Everything happens on your own computer: nothing is uploaded, and your
originals are only read, never changed.

<!-- Screenshot of the editor: add docs/images/editor.png, then replace this comment with
![The editor: media, timeline and preview](docs/images/editor.png) -->

## Three ways to use it

| | What it is | For |
| --- | --- | --- |
| [Launcher](docs/guides/launcher.md) | one file: a double click opens the editor | your own PC |
| [Editor](docs/guides/editor.md) | a local web page (in Italian) to look at the plan, change it and export the video | your PC, or a server through SSH |
| [Command line](docs/guides/command-line.md) | analysis, plan and video in one command | long jobs, servers without a display |

They work on the same project files, so you can start with one and continue with another.

## Quick start

You need Linux with Docker Engine and the Docker Compose plugin.

### With the launcher

Download `vacation-memories-X.Y.Z-linux-x86_64` from the
[releases](https://github.com/dima91/vacation-memories/releases), then:

```sh
chmod +x vacation-memories-X.Y.Z-linux-x86_64
./vacation-memories-X.Y.Z-linux-x86_64
```

The window asks for your folders, downloads what it needs (several GB, only once) and opens the editor.

### From the repository

```sh
cp .env.example .env                                # then set HOST_UID, HOST_GID, MEDIA_DIR, MUSIC_DIR and WORK_DIR
mkdir -p dev-media music work                       # or the folders named in .env
docker volume create vacation-ollama-models
docker compose build app
docker compose run --rm -T app doctor               # checks the installation; downloads the vision model (3.3 GB)
docker compose run --rm -T app --duration 3m        # writes memories.mp4 in WORK_DIR
```

On a machine without an Intel GPU (`/dev/dri`), first remove `:compose.intel-gpu.yaml` from `COMPOSE_FILE` in `.env`.
To do without the vision model, and its download, add `--no-deps` after `--rm` and `--no-ai` at the end of the last two
commands. The details are in [Installation](docs/guides/installation.md).

To try it first on a made-up vacation, follow [Your first video](docs/tutorials/first-video.md).

## Requirements

- Linux with Docker; Python, FFmpeg and the libraries are in the images. Google Chrome is optional, for the launcher.
- An Intel GPU is optional: without it the vision model runs on the CPU, more slowly.
- Disk: about 3.3 GB for the model, the images, and about twice the size of the final video.

## Privacy

The photos are mounted read-only and never leave the machine: the vision model runs in a local container, and the
program has no route to the Internet. The editor has no password, and answers only on `127.0.0.1`.
More in [Privacy](docs/privacy.md).

## Documentation

- [All the documentation](docs/README.md), by what you want to do
- [How the video is built](docs/guides/how-the-video-is-built.md), and the known limits
- [Troubleshooting](docs/troubleshooting.md)
- [Architecture](docs/architecture.md) and [testing](docs/development/testing.md), to work on the code
- [Contributing](CONTRIBUTING.md) and [reporting a vulnerability](SECURITY.md)
- [Changelog](CHANGELOG.md)

## License

MIT, see [LICENSE](LICENSE).
