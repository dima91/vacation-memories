# Installation

For the editor on your own PC, the [launcher](launcher.md) is quicker: it needs no repository and no `.env`.

## Requirements

- Linux with Docker Engine and the Docker Compose plugin. Nothing else is installed on the host: Python, FFmpeg
  and the libraries are in the images.
- Optional: an Intel GPU (`/dev/dri`) for the vision model. Without it the model runs on the CPU, more slowly.
  The program also works without any AI (`--no-ai`).
- Optional, for the launcher only: Google Chrome. Without it the editor opens in your default browser.
- Disk: about 3.3 GB for the vision model, the images, and a working folder with room for the segments (about twice the
  size of the final video).

## Steps

The same steps apply to the development PC and to the server; only `.env` differs.

1. Copy the repository to the machine and create `.env` from the example:

   ```sh
   cp .env.example .env
   ```

   Then edit `.env`:

   - `HOST_UID` and `HOST_GID`: the output of `id -u` and `id -g`, so the files in the working folder belong to
     you;
   - `MEDIA_DIR`: the folder with the photos and clips (mounted read-only). On the development PC keep
     `./dev-media`, with synthetic media only;
   - `MUSIC_DIR`: the folder with the background music (mounted read-only);
   - `WORK_DIR`: the working folder (cache, plan, logs, video). It needs room for the segments: about twice the
     size of the final video;
   - `COMPOSE_FILE`: remove `:compose.intel-gpu.yaml` on machines without `/dev/dri`; add
     `:compose.selinux.yaml` on hosts with SELinux;
   - optional: `ASSUME_TZ`, the time zone of the vacation (for example `Europe/Rome`), used for the files without
     a date in their metadata and for Android clips (see [Time order](how-the-video-is-built.md), step 2), and `OLLAMA_MODEL`, the vision model
     (default `qwen3-vl:4b-instruct-q4_K_M`).

2. Create the folders and the volume of the models, which the compose file does not create by itself:

   ```sh
   mkdir -p dev-media music work      # or the folders named in .env
   docker volume create vacation-ollama-models
   ```

3. Build the image and check the installation:

   ```sh
   docker compose build app
   docker compose run --rm -T app doctor
   ```

   The first start of Ollama downloads the vision model (about 3.3 GB) through the `ollama-pull` service. A server
   without Internet needs the images and the models volume from another machine: see [Server without Internet](server.md#server-without-internet).

4. Optional: measure the speed of the vision model on this machine with `docker compose run --rm -T app bench
   vision` (synthetic images; `--images /media/<folder>` uses your own photos, `--count N` how many). See also
   [Troubleshooting](../troubleshooting.md).

On the development PC, `./dev-media` can be filled with a synthetic vacation:

```sh
docker compose --profile dev build
docker compose run --rm -T dev python -m vacation_memories.evaluate.synthetic_media dev-media/vacation --vacation
```

Every variable of `.env` is in [Configuration](../reference/configuration.md#environment-variables).

## Updating

After a change of the code (a `git pull`, or your own), rebuild the image, which holds a copy of it:

```sh
docker compose build app          # `editor` is the same image
docker compose run --rm -T app doctor
```

The cache in the working folder is keyed by the relative path, the size and the modification time of each file (and by
the analysis parameters), so an update does not make you analyze everything again; a file that changed is analyzed
again, and a cache from an incompatible version is rebuilt by itself. Copying the media with a tool that resets the
modification times (without `rsync -t` or `cp -p`) empties the cache.
