# Configuration

## Environment variables

All of them go in `.env` (the template is `.env.example`) or in the shell, which wins over `.env`. Only the first five rows
are needed; the rest has a default.

| Variable | Default | Meaning |
| --- | --- | --- |
| `MEDIA_DIR` | `./dev-media` | photos and clips, mounted read-only |
| `MUSIC_DIR` | `./music` | background music, mounted read-only |
| `WORK_DIR` | `./work` | cache, plans, logs, videos |
| `HOST_UID`, `HOST_GID` | `1000` | the user the containers run as: use `id -u` and `id -g` |
| `COMPOSE_FILE` | `compose.yaml:compose.intel-gpu.yaml` | the compose files in use (see [Docker](docker.md)) |
| `OLLAMA_MODEL` | `qwen3-vl:4b-instruct-q4_K_M` | vision model |
| `OLLAMA_VULKAN` | unset | `0` turns the Vulkan backend of Ollama off (see [Troubleshooting](../troubleshooting.md)) |
| `ASSUME_TZ` | unset | time zone of the files without a date in their metadata, and of Android clips |
| `EDITOR_ALLOWED_HOSTS` | `127.0.0.1:8080,localhost:8080` | `Host` values the editor accepts (SSH tunnel on another port) |
| `APP_VERSION` | `dev` | version written in the image label |
| `VM_IMAGE` | `vacation-memories:local` | image of `app` and `editor`; the launcher sets it to the one on Docker Hub |
| `IMAGE_REPO` | unset | Docker Hub repository written into the launcher; read only by `launcher-build` |

## Configuration file

Every option can also come from a TOML file (`--config`, or the `VACATION_MEMORIES_CONFIG` variable) or from a
`VACATION_MEMORIES_<OPTION>` variable; the command line wins over the variables, which win over the file. The
`app` service reads `docker/compose.toml`. The weights, thresholds and shares of the selection are in the
`[selection]` table, for example:

```toml
duration = "4m"
music_dir = "/music"          # the root of the music: --music and the tracks of the plan are relative to it
music = "track.mp3"

[selection]
technical_threshold = 0.3     # below it a shot is discarded as blurred, dark or badly exposed
narrative_weight = 0.7        # with technical_weight, adds up to 1
technical_weight = 0.3
video_shot_max_seconds = 12   # longest continuous shot; equal to video_max_seconds (8) turns the shots off
ai_samples_per_segment = 3    # frames of each part of a clip shown to the vision model (default 1)

[selection.sections.opening]
share = 0.08                  # the shares of the five sections add up to 1
[selection.sections.development]
share = 0.47
```

The names and default values are in `vacation_memories/planning/selection_config.py`.

With `ai_samples_per_segment` above 1 the vision model sees several frames of each part of a clip, evenly spaced
(with 3: at a quarter, half and three quarters), so a part whose content changes is judged better. A photo is always
one frame. The answers become one: the mean of the values, the most frequent category and moment type, the
description of the middle frame, and people if any frame has them; the middle frame decides a tie. Each frame is a
request to the model: with `--ai-frames` the AI takes about that many times longer on the clips; with a time budget
it reaches fewer photos and clips, about a third with 3. The answers already cached are kept. The editor sets it
for one project with "Fotogrammi per momento video" in the advanced settings, and one run of the CLI with
`--ai-samples-per-segment`; left unset, the `[selection]` table of `docker/compose.toml` decides. `--resume` needs
the same value as the interrupted run.
