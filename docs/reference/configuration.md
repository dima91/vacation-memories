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

The [launcher](../guides/launcher.md) does not read this file: it asks for the same things in its window.

## Configuration file

Every option can also come from a TOML file (`--config`, or the `VACATION_MEMORIES_CONFIG` variable) or from a
`VACATION_MEMORIES_<KEY>` variable, for example `VACATION_MEMORIES_DURATION=4m`. When a value is set in more than one place,
the first of these wins:

1. the command line;
2. the `VACATION_MEMORIES_…` variables (an empty one counts as unset);
3. the configuration file;
4. the default.

The `app` and `editor` services read `docker/compose.toml`, and the editor passes the settings of each project on the command
line, so they win over the file. Compose hands over to the containers only the variables named in `compose.yaml`: for a
single run use the options, for a lasting change edit `docker/compose.toml`. An unknown key, or a value out of range, stops
the program with code 2 and a message that names it.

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

## General keys

These keys have an option with the same name, described in the [command-line reference](cli.md): `input`, `workdir`,
`log_file`, `log_format`, `quiet`, `nice`, `assume_tz`, `jobs`, `hwaccel`, `ollama_url`, `allow_remote_ollama`, `require_ai`,
`no_ai`, `no_audio_analysis`, `model`, `ai_frames`, `ai_samples_per_segment`, `ai_time_budget`, `ai_timeout`, `music`, `output`,
`duration`, `aspect`, `resolution` and `structure`. In the file, the options without a value are `true` or `false`.

These keys have no option:

| Key | Default | Accepted | Meaning |
| --- | --- | --- | --- |
| `music_dir` | none; `/music` with Compose | a folder | the root of the music: `--music` and the tracks of the plan are relative to it |
| `ai_resolution` | `512` | 128 to 768 | long side, in pixels, of the image sent to the vision model |
| `ai_max_concurrency` | `1` | at least 1 | requests to the vision model at the same time |
| `ai_unload_model` | `true` | `true`, `false` | free the memory of the vision model at the end of the AI analysis |
| `threads_per_job` | from the cores | at least 1 | threads of each parallel process |
| `block_size` | from the memory, at most 40 | at least 1 | clips assembled together in the last phase of the rendering; lower it if the memory is not enough |
| `cache_memory_mb` | from the memory, at most 1024 | at least 1 | memory for a cache, in MB. `doctor` shows it, but no part of the program uses it yet |
| `fade_in_seconds` | `1.0` | 0 or more | fade from black at the start of the video |
| `fade_out_seconds` | `3.0` | 0 or more | fade to black, and of the music, at the end |
| `transition_duration` | `0.8` | 0 or more | length the editor gives to a new "Passaggio per un colore" |
| `transition_min_duration` | `0.2` | 0 or more | shortest transition: a shorter one is left out |
| `duration_tolerance` | `0.2` | 0 or more | seconds the final file may differ from the planned duration before the checks fail |
| `transition_max_fraction` | `0.25` | above 0, up to 0.5 | accepted and **ignored**: it has no effect since schema 5 of the plan. Old files still load |

`OLLAMA_HOST`, a variable of Ollama itself, gives the address when nothing else does.

## The `[selection]` table

It decides which moments are chosen and how long they last. The values are initial ones, meant to be tuned: change one at a
time and compare the results with [`evaluate`](../guides/evaluation.md). These keys exist only in the file, except
`ai_samples_per_segment`. Numbers cannot be negative.

### Score

Each candidate gets a technical and a narrative score, between 0 and 1. The final score is their weighted sum.

| Key | Default | Meaning |
| --- | --- | --- |
| `technical_threshold` | 0.35 | below it a shot is discarded as blurred, dark or badly exposed |
| `max_black_fraction` | 0.5 | a part of a clip that is black for more than this fraction is discarded |
| `narrative_weight` | 0.65 | weight of the narrative score; with `technical_weight` it adds up to 1 |
| `technical_weight` | 0.35 | weight of the technical score |

The narrative score is the weighted mean of the components that are known. Without the vision model, `ai_value_weight` and
`variety_weight` do not count.

| Key | Default | Meaning |
| --- | --- | --- |
| `ai_value_weight` | 0.45 | the narrative value given by the vision model |
| `uniqueness_weight` | 0.15 | how different the shot is from the others |
| `variety_weight` | 0.15 | how rare its category and moment type are |
| `motion_weight` | 0.10 | how much moves in it |
| `temporal_weight` | 0.15 | how few other shots there are around the same time |
| `audio_weight` | 0.15 | how interesting its sound is; only for clips whose sound was analyzed |
| `audio_threshold` | 0.6 | from this score the sound is interesting: it is heard in the video, and can save a clip with a poor picture |
| `full_motion` | 0.08 | change of brightness between frames that counts as full motion |
| `photo_motion` | 0.3 | the motion given to a photo, which has none |
| `temporal_window_minutes` | 30.0 | shots closer than this belong to the same moment |

### Repetitions and balance

| Key | Default | Meaning |
| --- | --- | --- |
| `redundancy_similarity` | 0.8 | from this similarity with a chosen shot, a candidate is penalized |
| `redundancy_penalty` | 0.5 | part of the score it loses |
| `max_same_moment_run` | 3 | clips of the same moment type in a row |
| `moment_share_penalty` | 0.3 | taken from the score of a moment type that is beyond its share |
| `transition_time_share` | 0.10 | largest part of the video for `transition` moments (linking material: roads, windows, waiting, arrivals) |
| `transition_min_narrative_value` | 3 | `transition` moments with a lower value from the vision model are discarded |
| `day_opener_bonus` | 0.15 | added to the shot that opens a day |
| `max_file_share` | 0.2 | largest part of the video from a single file |
| `min_file_cap_seconds` | 10.0 | a file may always give at least this many seconds |

`moment_shares` is a table with the share of the video each moment type should stay within. It is a preference, not a limit:

```toml
[selection.moment_shares]    # the defaults
scenery = 0.25
social = 0.30
action = 0.25
detail = 0.15
transition = 0.10
other = 0.15
```

### Duration of the clips

All in seconds. Every minimum must be at least `min_clip_seconds` and at most its maximum.

| Key | Default | Meaning |
| --- | --- | --- |
| `min_clip_seconds` | 2.0 | the shortest clip |
| `photo_min_seconds` | 3.0 | photo, shortest |
| `photo_max_seconds` | 4.0 | photo, longest |
| `video_min_seconds` | 3.0 | moment of a clip, shortest |
| `video_max_seconds` | 8.0 | moment of a clip, longest |
| `video_shot_max_seconds` | 15.0 | longest continuous shot, when a clip has more good moments in a row; equal to `video_max_seconds` turns the shots off |
| `opening_clip_max_seconds` | 3.0 | longest clip in the opening |
| `detail_max_seconds` | 3.0 | longest `detail` moment |
| `scenery_extra_seconds` | 0.5 | added to the minimum and the maximum of `scenery` moments |
| `closing_photo_min_seconds` | 4.0 | photo in the closing, shortest |
| `closing_photo_max_seconds` | 5.0 | photo in the closing, longest |
| `closing_video_min_seconds` | 5.0 | moment of a clip in the closing, shortest |
| `closing_video_max_seconds` | 8.0 | moment of a clip in the closing, longest |
| `closing_short_min_seconds` | 3.0 | shortest clip in the closing of a short video |
| `closing_dissolve_seconds` | 1.5 | the fade to black and back before the closing, half of it on each side |
| `short_target_seconds` | 60.0 | a video shorter than this uses the `short_…` values, and the compressed structure |
| `short_photo_min_seconds` | 2.0 | photo in a short video, shortest |
| `short_photo_max_seconds` | 3.0 | photo in a short video, longest |
| `short_video_min_seconds` | 2.0 | moment of a clip in a short video, shortest |
| `short_video_max_seconds` | 4.0 | moment of a clip in a short video, longest |

### Structure

| Key | Default | Meaning |
| --- | --- | --- |
| `min_section_seconds` | 2.0 | a section with less time than this is merged with its neighbor |
| `compressed_min_clips` | 15 | with fewer usable clips the structure is compressed |
| `compressed_opening_max_seconds` | 5.0 | longest opening of the compressed structure |

`sections` has a table for each part of the story: `share` is its starting part of the video, `min` and `max` the range it may
move in when the material is not enough. The five shares add up to 1.

```toml
[selection.sections]         # the defaults
opening = { share = 0.10, min = 0.05, max = 0.15 }
beginning = { share = 0.20, min = 0.15, max = 0.25 }
development = { share = 0.45, min = 0.35, max = 0.55 }
finale = { share = 0.20, min = 0.15, max = 0.25 }
closing = { share = 0.05, min = 0.03, max = 0.08 }
```

### Vision model

| Key | Default | Meaning |
| --- | --- | --- |
| `ai_frames_per_clip` | 3.0 | the AI analyzes at most this many candidates for each clip the video needs |
| `ai_samples_per_segment` | 1 | frames of each part of a clip the model sees; see below |

### More frames for each part of a clip

With `ai_samples_per_segment` above 1 the vision model sees several frames of each part of a clip, evenly spaced
(with 3: at a quarter, half and three quarters), so a part whose content changes is judged better. A photo is always
one frame. The answers become one: the mean of the values, the most frequent category and moment type, the
description of the middle frame, and people if any frame has them; the middle frame decides a tie. Each frame is a
request to the model: with `--ai-frames` the AI takes about that many times longer on the clips; with a time budget
it reaches fewer photos and clips, about a third with 3. The answers already cached are kept. The editor sets it
for one project with "Fotogrammi per momento video" in the advanced settings, and one run of the CLI with
`--ai-samples-per-segment`; left unset, the `[selection]` table of `docker/compose.toml` decides. `--resume` needs
the same value as the interrupted run.
