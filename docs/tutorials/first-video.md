# Your first video

In this tutorial you make a short video twice: first with the command line, then with the editor, where you also change it. It
uses a made-up vacation that the program generates, so you can try everything before you point it at your own photos. It takes
about 15 minutes, plus the time to build the images.

You do not need the vision model, nor its download.

## 1. Prepare

You need Linux with Docker and the Compose plugin, and a copy of the repository. In its folder:

```sh
cp .env.example .env
id -u; id -g
```

Open `.env` and set `HOST_UID` and `HOST_GID` to the two numbers. On a machine without an Intel GPU (no `/dev/dri`), also remove
`:compose.intel-gpu.yaml` from `COMPOSE_FILE`. If you already have a `.env`, keep it and skip this step.

Then build the program, and the image that generates the vacation. The first time it takes several minutes:

```sh
docker compose build app
docker compose build dev
```

## 2. Generate a vacation

```sh
docker compose run --rm -T dev python -m vacation_memories.evaluate.synthetic_media dev-media/tutorial/vacation --vacation
```

```text
wrote 64 files to dev-media/tutorial/vacation
```

They are 60 photos and 4 clips, with drawings in place of landscapes, over three days.

Now use this folder, with a working folder of its own. Variables set in the shell win over `.env`, and last until you close the
terminal, so **use the same terminal** up to the end:

```sh
export MEDIA_DIR=./dev-media/tutorial WORK_DIR=./work/tutorial
mkdir -p music work/tutorial
docker volume create vacation-ollama-models
docker compose run --rm -T --no-deps app doctor --no-ai
```

The last line must be `Result: ok`. Otherwise the lines marked `FAIL` say what is wrong, and
[Troubleshooting](../troubleshooting.md) what to do.

## 3. Look at the plan

```sh
docker compose run --rm -T --no-deps app --no-ai --dry-run --duration 45s
```

- `--no-ai` leaves out the vision model, and `--no-deps` does not start it;
- `--dry-run` analyzes the photos and decides what to show, without making the video.

After a few seconds the last lines are like these:

```text
Plan (compressed structure): 18 clip(s), planned 45.0 s of 45.0 s requested, output 1920x1080 at 30 fps
  opening           4.5 s    2 clip(s)
  body             37.5 s   15 clip(s)
  closing           3.0 s    1 clip(s)
  ...
Plan saved to /work/edit_plan.json
```

The structure is "compressed" because the video is shorter than a minute: a longer one tells a story in five parts. `/work` is the
name of your `WORK_DIR` inside the container, so the plan is in `work/tutorial/edit_plan.json`. It is a text file that lists the 18
clips, each with the `reason` it was chosen.

## 4. Make the video

First a quick preview, to see whether you like it:

```sh
docker compose run --rm -T --no-deps app --render-only --preview
```

Open `work/tutorial/memories_preview.mp4` with your video player. Then the real one, in about a minute:

```sh
docker compose run --rm -T --no-deps app --render-only
```

```text
Video: /work/memories.mp4
Duration: requested 45.0 s, planned 45.0 s, obtained 45.0 s
```

Two warnings in the output are normal here: the clips are "scaled up", because the made-up photos are small, and the address of
Ollama "is not local", because it is another container (nothing is sent to it in this tutorial).

The video is `work/tutorial/memories.mp4`. `--render-only` uses the plan as it is: that is why you could look at it first, and could
also have changed it.

## 5. Change it in the editor

```sh
docker compose up -d editor nginx
```

Open <http://127.0.0.1:8080>. The page is in Italian; the labels to look for are in quotes.

1. The list "Cartelle" shows your folders, with `vacation` and its 60 photos and 4 videos. Press "Apri" on it.
2. In the settings write `0:45` in "Durata del video", choose "No, analizza senza IA" and press "Analizza". The editor keeps each
   folder apart from the command line, so it analyzes this one again, in a few seconds.
3. When it says "Piano pronto", press "Apri l'editor". You see the media on one side, the preview and the details of the
   selected clip on the other, and the timeline below.
4. Click a photo in the timeline and drag one of its two handles, to make it longer. Drag another clip to a new place. Every
   change is saved by itself, and Ctrl+Z takes it back.
5. In the "Foto" tab choose a photo that is not in the video, and drag it onto the timeline.
6. Press "Esporta video" at the top, leave the name `memories` and press "Avvia l'esportazione". At the end the page says where
   the file is and lets you download it.

Then stop the editor:

```sh
docker compose stop editor nginx
```

## 6. Clean up

```sh
rm -r dev-media/tutorial work/tutorial
unset MEDIA_DIR WORK_DIR
```

## What next

- **Your own photos**: set `MEDIA_DIR` and `WORK_DIR` in `.env` to your folders and do the same, with a longer `--duration`. Your
  photos are only read, never changed. For music, put a track in `MUSIC_DIR` and add `--music track.mp3`.
- **Better choices**: without `--no-ai` and `--no-deps` the vision model looks at the photos and tells a landscape from a
  dinner with friends. The first time it downloads 3.3 GB.
- **No terminal**: the [launcher](../guides/launcher.md) opens the editor with a double click.
- **What it does, and why**: [How the video is built](../guides/how-the-video-is-built.md).
