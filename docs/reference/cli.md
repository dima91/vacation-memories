# Command-line reference

```text
docker compose run --rm -T app [options]                 # analysis, plan and video
docker compose run --rm -T app <command> [options]       # doctor, bench, serve, evaluate
```

`docker compose run --rm -T app --help`, or `<command> --help`, prints the same options in short. Options are written in
full: abbreviations are refused. For examples, see [Command line](../guides/command-line.md).

Most options are also keys of the configuration file and `VACATION_MEMORIES_…` variables, with the same name and
underscores: `--ai-timeout` is `ai_timeout` and `VACATION_MEMORIES_AI_TIMEOUT` (see [Configuration](configuration.md)). The
exceptions are `--config`, `--preview`, `--version`, the modes, and the options that belong to one command.

## The video

These options are for the run without a command.

| Option | Default | Meaning |
| --- | --- | --- |
| `--duration` | `5m` | length of the video: `300`, `90s`, `5m`, `1m30s`, `05:00`, `1:05:00`. At least 15 s; above 20 minutes there is a warning |
| `--resolution` | `1080p` | `480p`, `720p`, `1080p`, `1440p`, `4k` (or `2160p`), or `WxH` such as `1920x1080`. A preset is the short side of the frame |
| `--aspect` | `16:9` | `16:9`, `9:16`, `1:1`, `4:3`. With `WxH` the ratio comes from the dimensions |
| `--structure` | `narrative` | `narrative` (opening, beginning, development, finale, closing), `chronological`, or `chronological-bookends` (opening, one chronological body, closing) |
| `--music` | none | background music, a file under the music folder (`/music/track.mp3`, or `track.mp3`); shorter tracks loop with a crossfade, longer ones fade out at the end. A plan with its own `music` tracks ignores it |
| `--output` | `memories.mp4` | the video file (`.mp4`); a relative path is inside the working folder. Never inside the media folder |
| `--preview` | off | quick trial: short side 540 px, 24 fps, fast encoder; writes `<name>_preview.mp4` |
| `--version` | | prints the version and exits |

Examples: `--resolution 1080p --aspect 9:16` gives 1080x1920; `--resolution 4k` gives 3840x2160;
`--resolution 1080x1350` keeps its own 4:5 ratio.

## Modes

The first three exclude each other.

| Mode | What it does |
| --- | --- |
| (none) | analysis, plan and rendering |
| `--analyze-only` | analysis only (technical, duplicates, AI), saved in the cache |
| `--dry-run` | analysis (from the cache when possible) and plan: prints the sections, the planned duration and rough time and space estimates, and saves `edit_plan.json`, without rendering |
| `--render-only` | renders the existing `edit_plan.json`, also after editing it by hand; `--resolution` and `--aspect` replace the saved ones, `--duration` is ignored |
| `--resume` | resumes the interrupted run of the working folder (see [Long jobs](../guides/server.md#long-jobs-on-a-server)) |

## Common options

Every command accepts them, before or after its name. Some have no effect on some commands: `doctor`, for example, does
not analyze anything.

### Folders, log and machine

| Option | Default | Meaning |
| --- | --- | --- |
| `--input` | `/media` with Compose, otherwise required | folder with the photos and clips, read with its subfolders |
| `--workdir` | `/work` with Compose, otherwise `./work` | [working folder](working-folder.md); never inside `--input` |
| `--config` | none (`docker/compose.toml` with Compose) | TOML [configuration file](configuration.md#configuration-file) |
| `--assume-tz` | none | time zone of the files without a date in their metadata and of Android clips, e.g. `Europe/Rome` (`ASSUME_TZ` in `.env`) |
| `--jobs` | `auto` | parallel processes: `auto` (from the cores and the memory) or a number |
| `--hwaccel` | `none` | hardware encoder: `none`, `auto`, or a name such as `vaapi`. It is used only if a test encode works; otherwise the software encoder, with a warning |
| `--nice` | `0` | lowers the priority of the process and its children, 0-19 |
| `--log-file` | `run.log` in the working folder | log file; its folder must exist |
| `--log-format` | `text` | `text` or `json` |
| `--quiet` | off | only warnings on the console |

### Vision model and sound

| Option | Default | Meaning |
| --- | --- | --- |
| `--no-ai` | off | without the vision model |
| `--require-ai` | off; on with Compose | stop with code 4 if the vision model is not available. `--no-ai` on the command line wins over the configuration file |
| `--model` | `qwen3-vl:4b-instruct-q4_K_M` | vision model served by Ollama (`OLLAMA_MODEL` in `.env`) |
| `--ai-time-budget` | `3000` | seconds the AI analysis may take; the best candidates go first |
| `--ai-frames` | none | analyze exactly this many photos and clip segments, in place of a time budget: the result is the same on any machine. Not together with `--ai-time-budget` |
| `--ai-samples-per-segment` | `1` | frames of each part of a clip the vision model sees (see [Configuration](configuration.md#more-frames-for-each-part-of-a-clip)) |
| `--ai-timeout` | `120` | seconds the vision model may take for one frame, with one retry |
| `--ollama-url` | `http://localhost:11434`; the `ollama` service with Compose | address of Ollama |
| `--allow-remote-ollama` | off; on with Compose | accept an Ollama that is not on this machine: the images travel over unencrypted HTTP |
| `--no-audio-analysis` | off | do not analyze the sound of the clips: it does not count in the choice, and the plan leaves every clip silent |

## Commands

### `doctor`

Checks the installation, and exits with 0 unless a check fails (code 4): Python, the image version, FFmpeg with the
encoders and filters it needs, the Python libraries, the HEIC decoder (a warning if missing), that the working folder is
writable and has free space, the container limits, Ollama with the model (not with `--no-ai`), and the model that
classifies the sound of the clips (a warning if missing). It has no options of its own.

### `bench vision`

Seconds per frame of the vision model on this machine.

| Option | Default | Meaning |
| --- | --- | --- |
| `--images` | synthetic images | folder with photos to use |
| `--count` | `5` | number of images |

### `serve`

The web server of the [editor](../guides/editor.md). Compose already runs it behind `nginx`.

| Option | Default | Meaning |
| --- | --- | --- |
| `--host` | `127.0.0.1` | address to listen on |
| `--port` | `8000` | port to listen on |
| `--allowed-host` | `127.0.0.1:8080` and `localhost:8080`, or the `VACATION_MEMORIES_EDITOR_HOSTS` variable | `HOST:PORT` the browser may use; repeat it for more than one. With Compose, set `EDITOR_ALLOWED_HOSTS` in `.env` |

### `evaluate synthetic`

Compares the real plan with random ones on a synthetic vacation (see [Evaluation](../guides/evaluation.md)).

| Option | Default | Meaning |
| --- | --- | --- |
| `--duration` | `90` | length of the planned edit |
| `--seeds` | `100` | random plans to compare with |
| `--dataset-seed` | `0` | seed of the synthetic vacation: another number, another vacation |

### `evaluate prepare`

Makes the previews and the review page for a blind comparison on your vacation.

| Option | Default | Meaning |
| --- | --- | --- |
| `--duration` | `90` | length of every variant |
| `--variants` | `full,random` | `full` plus any of `random`, `no-ai`, `technical-only` |
| `--seed` | drawn, and recorded | seed of the random variant |
| `--run-id` | date and time | name of the folder in `eval/` |
| `--music` | none | background music of the previews |
| `--aspect` | `16:9` | shape of the previews |

### `evaluate report`

Writes the report and the anonymous summary from the ratings.

| Option | Default | Meaning |
| --- | --- | --- |
| `--run-id` | the latest one | the prepared run |
| `--ratings` | `ratings.json` in the folder of the run | ratings exported by the page; a relative path is inside the working folder |

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | done, also with too little material: the video is shorter and the log says why |
| `1` | error: see the log |
| `2` | invalid usage or configuration, or an invalid plan |
| `3` | the final file failed the checks: it is left as `<name>.partial.mp4` |
| `4` | something is missing: FFmpeg, free space, or Ollama with `--require-ai` |
| `5` | the working folder is in use by another run |
| `128 + signal` | interrupted, and ready for `--resume`: `130` Ctrl-C, `143` `docker stop`, `129` SIGHUP |

What to do for each of them is in [Troubleshooting](../troubleshooting.md#a-run-stops-with-an-error-code).
