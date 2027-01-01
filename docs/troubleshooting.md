# Troubleshooting

Each entry has the message you see, why it happens and what to do. Start with these:

```sh
docker compose run --rm -T app doctor        # checks the installation; the lines marked FAIL say what is wrong
tail -n 50 work/run.log                      # the log, in your WORK_DIR
docker compose logs editor nginx ollama      # the services
```

The launcher has its own log, `~/.config/vacation-memories/launcher.log`. The logs hold file names of your photos: read them
before you share them.

## The containers do not start

### `required variable MEDIA_DIR is missing a value: set MEDIA_DIR in .env`

The same message can name `HOST_UID` or `HOST_GID`. There is no `.env`, or the variable is empty in it. Create the file
with `cp .env.example .env` and fill it in (see [Installation](guides/installation.md#steps)).

### `bind source path does not exist`

A folder named in `.env` (`MEDIA_DIR`, `MUSIC_DIR` or `WORK_DIR`) does not exist, and Compose does not create it, so that a
typing mistake is not hidden. Create it with `mkdir -p`, or correct the path.

### `external volume "vacation-ollama-models" not found`

The volume of the vision models is created by hand, once: `docker volume create vacation-ollama-models`.

### `error gathering device information while adding custom device "/dev/dri"`

The machine has no Intel GPU, but the compose file for it is in use. Remove `:compose.intel-gpu.yaml` from `COMPOSE_FILE` in
`.env`.

### `Bind for 127.0.0.1:8080 failed: port is already allocated`

Another container uses port 8080. It is often another copy of the editor, for example the one of the launcher.
`docker ps --filter publish=8080` names it: stop it, then start the editor again.

## A run stops with an error code

The last line that starts with `error:` has the reason. The codes are in the
[command-line reference](reference/cli.md#exit-codes).

### Code 1: `no usable material: nothing to render`

No photo or clip passed the analysis. Check that `MEDIA_DIR` is the right folder, and that it holds JPEG, PNG or HEIC photos,
or MP4, MOV or MKV clips: other files are ignored. For any other code 1, read `run.log`.

### Code 2: the options, the configuration or the plan are not valid

The message names the option or the key. Some that are less obvious:

| Message | What to do |
| --- | --- |
| `the input folder does not exist or is not a folder` | `--input` is a path **in the container**: `/media/<folder>`, not the one on your disk |
| `the music file does not exist` | the same: `/music/<file>`, or just the file name, for a file in `MUSIC_DIR` |
| `the output … is inside the input folder` | the program never writes among your photos: give a name, or a path in `/work` |
| `--resume with parameters different from the interrupted run` | repeat the command of the interrupted run exactly, with `--resume` added; the message lists the differences. To change something, run without `--resume`: the cache is used anyway |
| `nothing to resume` | no run was started in this working folder: leave out `--resume` |
| `invalid plan … elements[3]: …` | a mistake in an `edit_plan.json` edited by hand: see [the edit plan](reference/edit-plan.md#editing-it-by-hand) |

### Code 3: `the final file failed the checks`

The video was made, but something in it is not as expected, such as its duration. It is left as `<name>.partial.mp4`. The
failed check is in `run.log` and in `render_report.json`. Run the same command again with `--render-only`; if it happens again,
please [report it](https://github.com/dima91/vacation-memories/blob/main/CONTRIBUTING.md#before-you-start).

### Code 4: something is missing

| Message | What to do |
| --- | --- |
| `Ollama is not reachable at …, and --require-ai is set` | start it with `docker compose up -d ollama`, and do not use `--no-deps`; or run without the vision model, with `--no-ai` |
| `the model … is not installed in Ollama` | download it with `docker compose run --rm -T ollama-pull` |
| `less than 512 MiB free in the workdir` | free some space in `WORK_DIR`; `segments/` can be deleted (see [the working folder](reference/working-folder.md)) |

### Code 5: `the workdir … is in use by another instance`

Another run, or a job of the editor, is working in the same folder. Wait for it, or stop it. To run two at the same time,
give them different working folders with `--workdir`.

### The working folder is not writable

`doctor` says `/work is not writable`, or a run says `cannot use the workdir`. `HOST_UID` and `HOST_GID` in `.env` must be the
output of `id -u` and `id -g`, and the folder must be yours: `ls -ld work` shows the owner.

## The video is not what you expected

### It is shorter than requested

The log says `insufficient material`. After the quality and duplicate filters there are not enough moments, and the program does
not fill the gap with poor or repeated ones. Ask for a shorter video, add photos, or lower `technical_threshold` in the
[configuration](reference/configuration.md#score).

### The structure is not the one you chose

The log says `compressed structure`. With less than a minute, or with fewer than 15 usable clips, the video has only a short
opening, one body and a closing clip.

### Photos or clips are in the wrong place, or on the wrong day

Files without a date in their metadata, often the ones received in a chat, use the date of the file, which is the day of the
copy. The report of the analysis in the editor lists them under "Data presa dalla modifica del file". Android clips have a date
in UTC. Set the time zone of the vacation, with `ASSUME_TZ` in `.env`, `--assume-tz` or "Fuso orario di riserva" in the settings of
the editor, and run the analysis again. For a file with a wrong date, move its clip in the editor.

### HEIC photos are missing

The log says `skipped N HEIC file(s): the pillow-heif decoder is not available`. The published image has the decoder and
`doctor` checks it: rebuild or update the image.

### There is no music

Without `--music`, or a track chosen in the editor, the video has only the sound of the clips. With a track chosen, look at the
plan: if it has its own `music` block, that one is used and `--music` is ignored.

## The editor

### The page says "Questo indirizzo non è consentito."

You opened the editor at an address it does not know, for example through an SSH tunnel on another port. Add the address to
`EDITOR_ALLOWED_HOSTS` in `.env` (`127.0.0.1:9090,localhost:9090`), then `docker compose up -d editor nginx`.

### "Progetto in uso da un altro processo: sola lettura"

A command-line run is working on the same project. The plan can be changed again when it ends.

### "Il piano è cambiato altrove"

Another tab, or the command line, wrote the plan after you opened it. "Ricarica" takes the version on the disk and loses the
change not yet saved; "Sovrascrivi" keeps yours, after a copy of the other one in `plan_history/`.

### "Anteprima non aggiornata"

You changed the plan after the last preview. Press "Aggiorna l'anteprima" to make it again; the export always uses the current
plan.

### A change of the code does not show up

The image holds a copy of the code and of the page: run `docker compose build editor`, then
`docker compose up -d editor nginx`, and reload the page.

## The launcher

| Message, or what happens | What to do |
| --- | --- |
| `Docker is not installed: the 'docker' command was not found.` | install Docker Engine and the Compose plugin |
| `This user cannot use Docker.` | add your user to the `docker` group, then log out and in again |
| `The Docker daemon is not running or cannot be reached.` | start Docker, for example with `sudo systemctl start docker` |
| `The image … could not be downloaded.` | check the network, then start the launcher again |
| `Google Chrome was not found and xdg-open is not available.` | install Google Chrome, or name another one with `--browser PATH` |
| `Ollama did not start; the editor works without it.` | you can go on without AI; the last line of the message has the reason |
| `Some containers may still be running.` | run `vacation-memories --stop` |
| A second start does nothing | a launcher is already running, perhaps still closing. Wait for its window to go away, or run `vacation-memories --stop` |
| This folder is refused | the folder for the projects must be new, empty, or already used by the application, and outside the one of the vacations |

## Ollama on the integrated Intel GPU is unstable

**Symptoms** (seen with Ollama 0.40.2, the Vulkan backend and an integrated Intel GPU):

- `docker compose logs ollama` shows `vk::Queue::submit: ErrorDeviceLost`, sometimes followed by
  `llama-server terminated` or `terminate called after throwing an instance of 'vk::DeviceLostError'`.
- The vision requests fail with `Ollama answered with status 500`.
- After a crash the model can be very slow (30-50 s per frame instead of a few seconds) and answer with
  degenerate text or with JSON cut off before the end (`Unterminated string ...` in the log).
- `docker compose exec ollama ollama ps` still says `100% GPU`.

The application tolerates this. A request is retried once, a frame without an answer keeps only its
non-semantic scores, and after 3 photos or clip parts in a row without an answer the AI analysis stops, leaving the
remaining ones without a semantic score. The next run starts from the frames that failed least. It is a problem of
the GPU driver stack, not of the application, but it can make the AI phase slow or incomplete.

### What to do

1. Restart Ollama to reset the GPU state: `docker compose restart ollama`.
2. If it happens again, run the model on the CPU, which is slower but stable:
   - set `OLLAMA_VULKAN=0` in `.env` (the line is in `.env.example`);
   - recreate the container, because the variable is read only at creation: `docker compose up -d ollama`;
   - or, to turn the GPU off altogether, remove `:compose.intel-gpu.yaml` from `COMPOSE_FILE` in `.env` and
     recreate the container the same way.
3. Check where the model runs. With the model loaded, `docker compose exec ollama ollama ps` shows the
   PROCESSOR column (`100% CPU`, `100% GPU` or a mix). `docker compose run --rm -T app bench vision` prints
   `model runs on: ...` and records it in `<workdir>/runtime_profile.json`.
4. Measure the difference: run `bench vision` with and without `OLLAMA_VULKAN=0` and compare the seconds
   per frame. The AI time budget adapts to the speed measured at the start of each run.

On a CPU a single frame can take longer than the default request timeout of 120 s. For one run, raise it with
`--ai-timeout` (or set `ai_timeout` in the configuration file, or the time for one frame in the advanced settings of the
editor):

```sh
docker compose run --rm -T app bench vision --count 2 --ai-timeout 600
```

To go back to the GPU, comment out `OLLAMA_VULKAN=0` again (or restore the override in `COMPOSE_FILE`) and run
`docker compose up -d ollama`.
