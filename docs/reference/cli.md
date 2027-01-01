# Command-line reference

## Main options

| Option | Meaning |
| --- | --- |
| `--duration` | length of the video: `300`, `90s`, `5m`, `1m30s`, `05:00`, `1:05:00` (default 5 minutes, minimum 15 s; above 20 minutes only a warning) |
| `--resolution` | `480p`, `720p`, `1080p` (default), `1440p`, `4k` (or `2160p`), or `WxH` such as `1920x1080`. A preset is the short side of the frame |
| `--aspect` | `16:9` (default), `9:16`, `1:1`, `4:3`. With `WxH` the ratio comes from the dimensions |
| `--music` | background music, a file under the music folder (`/music/track.mp3`, or `track.mp3`); shorter tracks loop with a crossfade, longer ones fade out at the end. A plan with its own `music` tracks ignores it |
| `--output` | the video file (`.mp4`); never inside the media folder |
| `--structure` | `narrative` (default: opening, beginning, development, finale, closing), `chronological` or `chronological-bookends` (opening, one chronological body, closing) |
| `--preview` | quick trial: short side 540 px, 24 fps, fast encoder; writes `<name>_preview.mp4` |
| `--no-ai`, `--require-ai` | without the vision model; or stop (code 4) if it is not available |
| `--model`, `--ai-frames`, `--ai-time-budget` | vision model, a fixed number of analyzed photos and clip segments, or the seconds the AI may take (default 3000) |
| `--ai-samples-per-segment` | frames of each part of a clip the vision model sees (default 1), in place of `ai_samples_per_segment` of the configuration |
| `--ai-timeout` | seconds the vision model may take for one frame (default 120), with one retry |
| `--no-audio-analysis` | do not analyze the sound of the clips: it does not count in the choice, and the plan leaves every clip silent |
| `--ollama-url`, `--allow-remote-ollama` | address of Ollama; one that is not on this machine is refused unless allowed |
| `--assume-tz` | time zone of the files without a date in their metadata and of Android clips, e.g. `Europe/Rome` (`ASSUME_TZ` in `.env`) |
| `--jobs`, `--hwaccel`, `--nice` | parallel FFmpeg processes (`auto` or a number), hardware encoder (default `none`), lower priority (0-19) |
| `--input`, `--workdir` | media folder and working folder; with Compose they are already set |
| `--log-file`, `--log-format`, `--quiet`, `--config` | see [Configuration](configuration.md) |
| `--version` | prints the version |

Examples: `--resolution 1080p --aspect 9:16` gives 1080x1920; `--resolution 4k` gives 3840x2160;
`--resolution 1080x1350` keeps its own 4:5 ratio.

## Modes

| Mode | What it does |
| --- | --- |
| (none) | analysis, plan and rendering |
| `--analyze-only` | analysis only (technical, duplicates, AI), saved in the cache |
| `--dry-run` | analysis (from the cache when possible) and plan: prints the sections, the planned duration and rough time and space estimates, and saves `edit_plan.json`, without rendering |
| `--render-only` | renders the existing `edit_plan.json`, also after editing it by hand; `--resolution` and `--aspect` replace the saved ones, `--duration` is ignored |
| `--resume` | resumes the interrupted run of the working folder (see [Long jobs](../guides/server.md#long-jobs-on-a-server)) |

## Other commands

| Command | What it does |
| --- | --- |
| `doctor` | checks the installation and exits with 0 unless a check fails: Python, the image version, FFmpeg with the encoders and filters it needs, the Python libraries, the HEIC decoder (a warning if missing), that the working folder is writable and has free space, the container limits, Ollama with the model (not with `--no-ai`), and the model that classifies the sound of the clips (a warning if missing) |
| `bench vision` | seconds per frame of the vision model on this machine; `--images <folder>` uses your own photos, `--count N` how many (default 5) |
| `serve` | the editor's web server (see [Editor](../guides/editor.md)); `--host` (default `127.0.0.1`), `--port` (default 8000) and `--allowed-host HOST:PORT`, repeatable. Compose already runs it behind `nginx` |
| `evaluate synthetic`, `prepare`, `report` | the measurement of the edit (see [Evaluation](../guides/evaluation.md)) |

Every command also takes the options that are not about the video itself: `--config`, `--input`, `--workdir`, the log
options, `--assume-tz`, `--jobs`, `--hwaccel`, `--nice` and the AI ones. `docker compose run --rm -T app <command> --help`
lists the options of each command.

## Exit codes

`0` done (also with too little material: the video is shorter and the log says why), `1` error,
`2` invalid usage or configuration, `3` the final file failed the checks (it is left as `<name>.partial.mp4`),
`4` something missing (FFmpeg, space, Ollama with `--require-ai`), `5` working folder in use, `128 + signal`
interrupted (130 Ctrl-C, 143 `docker stop`, 129 SIGHUP).
