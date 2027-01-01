# The API of the editor

The page of the editor talks to its server through this HTTP API. It is an **internal API**: it can change in any version,
without notice. It is described here for who works on the editor, or wants to read the state of a project from a script.

The base address is `http://127.0.0.1:8080/api`. Requests and answers are JSON, except the media. The types are in
`frontend/src/api/types.ts`, and real answers in `tests/fixtures/editor/`.

## Rules for every request

- **`Host`** must be one of the addresses of the editor (`127.0.0.1:8080` and `localhost:8080`, or `EDITOR_ALLOWED_HOSTS`).
  Only `/health` answers to any `Host`.
- **`Origin`** is required on every `POST` and `PUT`, and must be `http://` followed by one of those addresses.
- **`Content-Type: application/json`** is required on every `POST` and `PUT`. The body may be at most 8 MiB.
- There are no CORS headers, so another web page cannot use the API. There is no password either: see
  [Access](../guides/editor.md#access).
- Paths are relative to the media folder or to the music folder, never absolute. Files, clips and tracks are named in
  the addresses by **opaque ids**, which you read from the other answers.

```sh
curl http://127.0.0.1:8080/api/folders
curl -X POST http://127.0.0.1:8080/api/projects -H 'Origin: http://127.0.0.1:8080' \
    -H 'Content-Type: application/json' -d '{"folder": "vacation"}'
```

## Endpoints

`{p}` is the id of a project.

| Method | Path | Use |
| --- | --- | --- |
| GET | `/health` | the editor responds: `status` and `version` (used by the healthcheck and the launcher) |
| GET | `/ai` | whether Ollama is reachable and has the model, as `doctor` |
| GET | `/folders` | folders under the media folder, with the number of photos and videos and the state of their project |
| POST | `/projects` | opens or creates the project of a folder; returns its id |
| GET | `/projects/{p}` | the [state of a project](#the-state-of-a-project) |
| PUT | `/projects/{p}/settings` | saves the [settings](#settings), all or some of them |
| GET | `/projects/{p}/plan` | the [plan](#the-plan), its revision and its limits |
| PUT | `/projects/{p}/plan` | saves the whole plan; needs `If-Match` |
| GET | `/projects/{p}/report` | the report of the analysis: files, times, discards, duplicates, AI, dates and problems; `{"present": false}` before the first analysis |
| GET | `/projects/{p}/catalog` | what can go in the video: photos, videos with their moments, transitions, colours and music tracks |
| GET | `/projects/{p}/thumb/{media}` | thumbnail (JPEG) of a photo or video; `?t=` chooses the second of a video |
| GET | `/projects/{p}/waveform/{track}` | peaks of the waveform of a music track |
| GET | `/projects/{p}/sound/{media}` | peaks of the sound of a whole video, 10 per second and at most 12000 |
| GET | `/projects/{p}/clip/{element}` | low-resolution preview of a clip of the plan, with its sound |
| GET | `/projects/{p}/stretch/{media}?start=&end=` | low-resolution preview of any range of a video, in seconds of the video; `end` may pass the declared duration by 0.5 s |
| GET | `/projects/{p}/source/{media}` | low-resolution preview of a whole video |
| POST | `/projects/{p}/jobs` | starts a [job](#jobs) |
| GET | `/projects/{p}/status` | the last job and its progress |
| POST | `/projects/{p}/jobs/cancel` | stops the running job in an orderly way; `{"stopping": false}` if there is none |
| GET | `/projects/{p}/video/{name}` | a preview or an exported video, by its name without extension; `?download=1` to save it |

The previews, the thumbnails and the waveforms are made on the first request and then cached in the `ui/` folder of the
project, so the first answer for a long video can take a while. Every media answer accepts a `Range` header with one range
(206, or 416 when it is outside the file).

## Open a project

`POST /projects` with the path of a folder, as listed by `/folders` (`.` is the media folder itself):

```json
{"folder": "vacation"}
```

The answer is 201 for a new project and 200 for an existing one:

```json
{"id": "vacation-1b24e0c1", "folder": "vacation", "state": "not_analyzed"}
```

`state` is `not_analyzed`, `incomplete` (new or changed files), `analyzed`, `plan_edited` or `rendered`.

## The state of a project

`GET /projects/{p}` returns:

| Field | Contents |
| --- | --- |
| `id`, `folder` | the project and its folder |
| `settings` | see [Settings](#settings) |
| `analysis` | `present`, `complete`, `files` (`total`, `analyzed`, `new_or_changed`, `removed`), `ai`, `generated_at`, and `problems`: those a new run may solve (`code`, `severity`, `count`) |
| `plan` | `present`, `edited`, `valid`, `revision`, `error` |
| `preview` | `present`, `name`, `modified`, and `outdated` when the plan changed after it |
| `exports` | the exported videos: `name`, `path` (from the working folder), `size`, `modified`, and `partial` for one that failed the checks |
| `job` | the last [job](#jobs), or `null` |
| `busy` | another process, such as the command line, is using the project: it is read-only |

## Settings

`PUT /projects/{p}/settings` takes some or all of these fields. They have the meaning, the format and the checks of the
[option of the command line](cli.md) named in the last column.

| Field | Default | A change needs | Option |
| --- | --- | --- | --- |
| `ai` | `null` | `analysis` | `true` is `--require-ai`, `false` is `--no-ai`, `null` uses the AI if it is available |
| `ai_time_budget` | `3000` | `analysis` | `--ai-time-budget`; `null` when `ai_frames` is set |
| `ai_frames` | `null` | `analysis` | `--ai-frames`; `null` when `ai_time_budget` is set |
| `ai_timeout` | `null` | `analysis` | `--ai-timeout`; `null` is the value of the configuration |
| `ai_samples_per_segment` | `null` | `analysis` | `--ai-samples-per-segment`; `null` is the value of the configuration |
| `audio_analysis` | `true` | `analysis` | `false` is `--no-audio-analysis` |
| `assume_tz` | `null` | `analysis` | `--assume-tz` |
| `duration` | `"5:00"` | `plan` | `--duration` |
| `structure` | `"narrative"` | `plan` | `--structure` |
| `aspect` | `"16:9"` | `render` | `--aspect` |
| `resolution` | `"1440p"` | `render` | `--resolution` |
| `music` | `[]` | `music` | `--music`: tracks of the music folder; only the first one is used, by a plan without a `music` block |
| `jobs` | `"auto"` | nothing | `--jobs` |
| `hwaccel` | `"auto"` | nothing | `--hwaccel` |
| `nice` | `0` | nothing | `--nice` |
| `auto_preview` | `true` | nothing | none: the page starts a preview after every new plan |

The answer has all the `settings` after the change, and `requires`: what must be done again for the change to take effect,
from the third column.

```json
{"duration": "3:00", "aspect": "9:16"}
```

With this body, `requires` is `["plan", "render"]`. Nothing starts by itself: the client starts the job.

## The plan

`GET /projects/{p}/plan` returns:

| Field | Contents |
| --- | --- |
| `revision` | identifies this version of the file |
| `plan` | the [edit plan](edit-plan.md) |
| `limits` | what the rules allow: for each clip, the range of its duration or of its trim and the room for its transitions; for the music, the range of its shift; for the sound, the highest volume |
| `duration` | length of the video, in seconds |
| `warnings` | `code` (`media_missing`, `duration_off` or `planner`), `message`, and the `element` when there is one |
| `refs` | for each clip, the opaque ids of its preview (`clip`) and of its file (`media`) |

`PUT /projects/{p}/plan` takes the whole plan (the content of `plan`) and the header `If-Match` with the `revision` you
read. It checks everything again, writes the file atomically and returns the same object as the `GET`, with the new
`revision`. If the file changed in the meantime the answer is 409 `revision_conflict`: read it again, or send
`If-Match: *` to overwrite it, after a copy in `plan_history/`. A plan that breaks a rule is refused with 400
`invalid_plan`, the `field` at fault and the list of the `violations`.

## Jobs

A job is a child process of the editor that runs the [command line](cli.md) on the project. Only one runs at a time, in the
whole editor. `POST /projects/{p}/jobs` answers 202 with the job.

| `type` | What it runs | Other fields of the body |
| --- | --- | --- |
| `plan` | the analysis and a new plan (`--dry-run`) | `ai`: overrides the setting for this job |
| `analysis` | only the analysis; the plan stays as it is (`--analyze-only`) | `ai` |
| `preview` | the preview of the whole video (`--render-only --preview`) | `name` of the video, `memories` by default |
| `export` | the final video (`--render-only`) | `name` |

```json
{"type": "export", "name": "memories"}
```

`name` is a plain file name without extension: up to 64 letters, digits, spaces, dots, dashes and underscores. It cannot
end with `_preview` or `.partial`.

`GET /projects/{p}/status` is meant to be asked every second. For a finished job it looks like this:

```json
{
  "job": {
    "id": "489543276355", "type": "export", "name": "memories", "state": "done",
    "started_at": "2026-12-27T20:05:00+00:00", "finished_at": "2026-12-27T20:05:40+00:00",
    "exit": {"code": 0, "key": "done", "message": "the job finished", "detail": null},
    "plan_revision": "fde7858295430ca7"
  },
  "progress": {
    "state": "done", "phase": "verifying the file", "done": 1, "total": 1, "eta_seconds": 0.0,
    "started_at": "2026-12-27T20:05:01+00:00", "updated_at": "2026-12-27T20:05:40+00:00"
  },
  "busy": false
}
```

- `state` of the job is `running`, `stopping`, `done`, `failed` or `interrupted`.
- `exit` is `null` while it runs. Its `key` follows the [exit code](cli.md#exit-codes): `done`, `failed`, `invalid_input`,
  `check_failed`, `missing_requirements`, `project_busy`, `interrupted`. `detail` is the error the command printed.
- `plan_revision` is the version of the plan a preview or an export started from.
- `progress` is the `status.json` of the working folder, or `null` when the job has not written it yet.

## Errors

An error has an HTTP status and this body. `field` is there when one field is at fault, and some codes add details of
their own.

```json
{"error": {"code": "invalid_settings", "message": "unknown setting: size", "field": "size"}}
```

The `code` is stable within a version, and the page translates it; the `message` is for the log and the developer.

| Status | Code | When |
| --- | --- | --- |
| 400 | `invalid_folder` | the folder is missing, or outside the media folder |
| 400 | `invalid_job` | unknown `type`, or `ai` is not `true` or `false` |
| 400 | `invalid_json` | the body is not valid JSON |
| 400 | `invalid_name` | the name of the video is not a plain file name |
| 400 | `invalid_plan` | the plan sent is malformed or breaks a rule (`violations`) |
| 400 | `invalid_settings` | unknown setting, or a value the command line would refuse |
| 400 | `invalid_time` | `t`, `start` or `end` are not seconds of the video |
| 403 | `forbidden_host` | the address is not one of the editor's |
| 403 | `forbidden_origin` | a `POST` or `PUT` that does not come from the page of the editor |
| 404 | `not_found` | no such endpoint, project, folder, file, clip, track or video |
| 404 | `no_plan` | the project has no plan yet |
| 405 | `method_not_allowed` | the path exists, but not with this method |
| 409 | `ai_unavailable` | the AI was asked for, but Ollama or its model is not there (`reason`, `model`) |
| 409 | `job_running` | another job is running, in this project or in another one |
| 409 | `no_plan` | a preview or an export without a plan |
| 409 | `plan_locked` | the plan cannot be saved while the `plan` job runs |
| 409 | `project_busy` | another process is using the project |
| 409 | `revision_conflict` | the plan changed after you read it (`revision` is the current one) |
| 413 | `body_too_large` | the body is over 8 MiB |
| 415 | `unsupported_media_type` | a `POST` or `PUT` without `Content-Type: application/json` |
| 422 | `invalid_plan` | the plan on disk is not valid, for example after an edit by hand |
| 422 | `no_sound` | the video has no sound |
| 422 | `unreadable_media` | the photo, video or track cannot be read |
| 428 | `if_match_required` | a plan sent without `If-Match` |
| 500 | `cannot_start` | the job could not start |
| 500 | `internal_error` | an unexpected error: see the log of `editor` |
| 500 | `plan_unreadable` | the plan file cannot be read from the disk |
