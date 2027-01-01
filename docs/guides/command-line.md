# Command line

```sh
docker compose run --rm -T app --duration 5m --music /music/track.mp3 --output memories.mp4
```

`--input` (`/media`, that is `MEDIA_DIR`) and `--workdir` (`/work`, that is `WORK_DIR`) come from the compose
configuration (`docker/compose.toml`). A relative `--output` is written in the working folder, so the video above
ends up in `WORK_DIR/memories.mp4`. The music comes from `MUSIC_DIR`, mounted as `/music`. Use `-T` whenever there
is no terminal (scripts, `cron`, `nohup`).

The media folder is read with all its subfolders. Photos: JPEG, PNG and, when the decoder is available (`doctor`
says so), HEIC/HEIF. Clips: MP4, MOV, MKV. Other files are ignored.

To use another media folder for a single session, without editing `.env`, export the variables in the shell: Compose
prefers them to `.env`, and closing the shell restores it.

```sh
export MEDIA_DIR=/path/to/photos WORK_DIR=$HOME/vacation-work
mkdir -p "$WORK_DIR"
docker compose run --rm -T app --duration 3m --preview
```

The compose configuration sets `require_ai = true`: if Ollama or the model is missing the run stops with code 4
instead of producing a video without AI. To run without the vision model, pass `--no-ai`; `--no-deps` also avoids
starting Ollama:

```sh
docker compose run --rm --no-deps -T app --no-ai --duration 90s
```

## A typical session

The three modes exclude each other. The analysis is cached in the working folder: a second run with another
duration, structure or format redoes only the selection, the plan and the rendering, so it is quick. A typical
session:

```sh
docker compose run --rm -T app --analyze-only          # long: decodes everything, asks the model
docker compose run --rm -T app --dry-run --duration 3m  # immediate: look at the plan
docker compose run --rm -T app --duration 3m --preview  # quick trial video
docker compose run --rm -T app --duration 3m --music /music/track.mp3
```
