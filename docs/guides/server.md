# Running on a server

## Long jobs on a server

A run on hundreds of files can take hours, mostly in the AI analysis and in the rendering. Do not tie it to an SSH
session: if the connection drops, the job can be stopped with it (in an orderly way, resumable, but stopped).

With `tmux`:

```sh
tmux new -s memories
docker compose run --rm -T app --duration 5m --music /music/track.mp3
# detach with Ctrl-b d; later: tmux attach -t memories
```

With `nohup`:

```sh
nohup docker compose run --rm -T app --duration 5m --music /music/track.mp3 > memories.out 2>&1 &
```

Follow the job from another session:

```sh
cat work/status.json        # phase, items done, estimated remaining time, state
tail -f work/run.log
```

A second run on the same working folder exits at once with code 5 and names the active one. An interrupted job
(Ctrl-C, `docker stop`, SIGHUP) exits with `128 + signal`: run the same command again with `--resume` added. The
parameters that change the result must stay the same (otherwise code 2); `--jobs`, `--hwaccel`, `--nice` and the
log options may change. The segments already rendered are reused.

## Copying the results

The video, the plan and the reports are in the working folder of the server (`WORK_DIR`). Copy them with `rsync`
or `scp`, for example:

```sh
rsync -av --progress server:/path/to/vacation-memories/work/memories.mp4 .
rsync -av server:/path/to/vacation-memories/work/{edit_plan.json,render_report.json,run.log} reports/
```

## Resource limits

Ollama and the program share the machine. The program reads the limits of its container (cgroup) and adapts the
number of parallel jobs and the memory it uses (`runtime_profile.json` and `doctor` show them). To limit the
services, put the limits in a file of your own and add it to `COMPOSE_FILE`:

```yaml
# compose.limits.yaml
services:
  app:
    cpus: 4
    mem_limit: 8g
  ollama:
    cpus: 4
    mem_limit: 8g      # at least the size of the model (about 3.3 GB) plus its context
```

```sh
COMPOSE_FILE=compose.yaml:compose.intel-gpu.yaml:compose.limits.yaml
```

## Server without Internet

The build downloads the base image and the packages, and Ollama downloads the model. On a machine that has
Internet, with the repository and Docker:

```sh
docker compose build app
docker volume create vacation-ollama-models
docker compose run --rm -T ollama-pull        # starts Ollama and downloads the model into the volume
docker compose stop ollama
docker save vacation-memories:local ollama/ollama:0.40.2 | gzip > vacation-images.tar.gz
docker run --rm -v vacation-ollama-models:/models:ro -v "$PWD":/backup --entrypoint tar \
    ollama/ollama:0.40.2 czf /backup/vacation-models.tar.gz -C /models .
```

Copy the two archives and the repository (without `.env`) to the server, then:

```sh
docker load < vacation-images.tar.gz
docker volume create vacation-ollama-models
docker run --rm -v vacation-ollama-models:/models -v "$PWD":/backup:ro --entrypoint tar \
    ollama/ollama:0.40.2 xzf /backup/vacation-models.tar.gz -C /models
cp .env.example .env     # and edit it, as in "Installation"
docker compose run --rm -T app doctor
```

The image is not built on the server: Compose builds only when `vacation-memories:local` is missing, and the
loaded one is there (do not add `--build`). To update the program, transfer a new image the same way.
