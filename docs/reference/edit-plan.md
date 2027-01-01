# The edit plan

`edit_plan.json`, in the [working folder](working-folder.md), is the list of the clips of the video with their durations,
transitions and sound. The analysis writes it, and the rendering only follows it. You can change it with the
[editor](../guides/editor.md) or by hand, and then render it with `--render-only`.

## An example

A photo, then a moment of a clip with its own sound, with a fade at each end and one track of music:

```json
{
  "schema_version": 5,
  "requested_duration": 15.0,
  "planned_duration": 9.5,
  "output": {"width": 1920, "height": 1080, "fps": 30.0},
  "assumed_tz": null,
  "elements": [
    {
      "id": "day1/IMG_0011.jpg",
      "origin": "planner",
      "source": "day1/IMG_0011.jpg",
      "type": "photo",
      "duration": 4.5,
      "duration_origin": "user",
      "section": "opening",
      "captured_at": "2023-07-14T16:40:00.000",
      "effects": [
        {"id": "fx-1", "type": "fade_in", "offset": 0.0, "duration": 1.0, "origin": "planner"}
      ]
    },
    {
      "id": "day1/VID_0000.mp4#4.000-9.000",
      "origin": "planner",
      "source": "day1/VID_0000.mp4",
      "type": "video",
      "start": 4.0,
      "end": 9.0,
      "effects": [
        {"id": "fx-2", "type": "fade_out", "offset": 3.0, "duration": 2.0, "origin": "user", "color": "navy"}
      ],
      "audio": {"start": 4.0, "end": 9.0, "volume": 0.8, "fade_in": 0.5, "fade_out": 0.5, "origin": "planner"}
    }
  ],
  "excluded": [
    {"source": "day1/IMG_0015.jpg", "start": null, "end": null, "reason": "user"}
  ],
  "music": {
    "tracks": [
      {"file": "track.mp3", "parts": [{"start": 0.0, "end": 9.5, "muted": false, "fade_in": 1.0, "fade_out": 0.0}]}
    ],
    "offset": 0.0
  }
}
```

## Editing it by hand

1. Change the file with a text editor. The order of `elements` is the order of the video.
2. Render it: `docker compose run --rm -T app --render-only --preview` for a quick look, then without `--preview`.

An unknown field, a missing one or a value of the wrong type stops the run with code 2 and a message that names the place,
such as `elements[3]: a photo needs a 'duration'`. A full run or `--dry-run` writes a new plan over yours, after a copy in
`plan_history/`.

All times are in seconds. In the tables below, a field without a default is required.

## The plan

| Field | Default | Meaning |
| --- | --- | --- |
| `schema_version` | | `5`. [Older plans](#older-plans) are still read |
| `requested_duration` | `null` | the `--duration` of the run |
| `planned_duration` | `null` | the sum of the clips |
| `output` | | `width` and `height` in pixels, both even, and `fps` (30 by default, at most 240). `--resolution` and `--aspect` replace the size |
| `assumed_tz` | `null` | the time zone given with `--assume-tz` |
| `runtime` | none | the report of the planner: how the sections were filled, whether a budget was redistributed, how much the AI covered, and why the video is shorter when the material is not enough. Only for reading |
| `elements` | | the clips, in the order of the video |
| `excluded` | `[]` | the moments deleted by hand, which the planner never chooses again |
| `music` | none | the music; without it, the `--music` file plays. With an empty `tracks` the video has no music |

## A clip (`elements`)

| Field | Default | Meaning |
| --- | --- | --- |
| `source` | | the file, relative to the media folder |
| `type` | | `photo` or `video` |
| `duration` | | length of a photo. For a video leave it out: it is `end` − `start` |
| `start`, `end` | | the moment of the video to show. Only for a video |
| `id` | from the file and its `start` and `end` | identifies the clip; unique in the plan |
| `origin` | `planner` | `planner`, or `user` for a clip added by hand |
| `duration_origin` | `planner` | who chose the length of a photo: `planner` or `user` |
| `effects` | `[]` | the [transitions](#a-transition-effects) |
| `audio` | none | the [sound](#the-sound-of-a-clip-audio) of a video; without it the clip is silent |

The other fields describe the clip and do not change the rendering: `section` (the part of the story), `reason` (why it was
chosen), `score` (`final`, `technical_score`, `narrative_score` and its `components`), `moment_type`, `category` and
`description` from the vision model, `captured_at` with its `date_source` (`exif`, `container` or `mtime`) and `assumed_tz`,
and `timestamp`, where the clip starts in the video, which the program computes.

## A transition (`effects`)

A transition always lives inside its clip, so the clips never overlap and the video lasts the sum of its clips. The fade
from black at the start and the one to black at the end are effects of the first and last clip. Between two clips there is
either a cut, or the `fade_out` of the first and the `fade_in` of the second.

| Field | Default | Meaning |
| --- | --- | --- |
| `id` | | unique in the plan |
| `type` | | `fade_in` (at the start of the clip), `fade_out` (at its end), or `dip` (to a color and back, anywhere) |
| `offset` | `0` | seconds from the start of the clip |
| `duration` | | length of the transition |
| `origin` | `planner` | `planner` or `user` |
| `color` | `black` | an FFmpeg color name such as `white` or `navy`, or `#RRGGBB` |

An effect that leaves its clip, overlaps another one, or lasts less than 0.2 s is reduced or left out, with a warning, and
`render_report.json` lists what was applied and what was changed (`effects`).

## The sound of a clip (`audio`)

The stretch of its own sound that is heard, faded as the picture is, with the music lowered under it. The planner writes
it where the sound is interesting.

| Field | Default | Meaning |
| --- | --- | --- |
| `start`, `end` | | seconds of the video file, inside the clip |
| `volume` | `1` | 0 is silence; the editor goes up to 1.5 |
| `fade_in`, `fade_out` | `0` | seconds |
| `origin` | `planner` | `planner` or `user` |

## A deleted moment (`excluded`)

| Field | Default | Meaning |
| --- | --- | --- |
| `source` | | the file, relative to the media folder |
| `start`, `end` | `null` | the moment of a video; both `null` for a photo |
| `reason` | `user` | always `user` |

## The music (`music`)

| Field | Default | Meaning |
| --- | --- | --- |
| `tracks` | `[]` | the tracks, one after the other |
| `offset` | `0` | positive, the music starts later; negative, it skips its beginning |

Each track has its `file`, relative to the music folder, and at least one of its `parts`:

| Field | Default | Meaning |
| --- | --- | --- |
| `start`, `end` | | seconds of the track |
| `muted` | `false` | the part lasts as long, but is silent |
| `fade_in`, `fade_out` | `0` | seconds |

The music beyond the end of the video is cut, with a fade-out as long as the last `fade_out` effect of the video (3 s without
one). Music that is shorter leaves the rest silent.

## Older plans

Plans of schema 1 to 4 are still read and rendered, and are written as schema 5 the next time they are saved. This stays so
in every 1.x version (see [What stays compatible](stability.md)). Versions of the program before schema 5 do not read the
new ones. What changes in the conversion:

- a cross-dissolve of `d` seconds becomes a `fade_out` and a `fade_in` of `d/2` each. The clips no longer overlap, so the
  video gets longer by the length of its dissolves, and a warning says so;
- the `transition_in` of a schema 1 plan follows the same path, and its global fades become effects of the first and last
  clip.

The details of every migration are in the
[specification of the editor](../specs/UI-SPEC.md#8-data-model-edit_planjson-schema-5).
