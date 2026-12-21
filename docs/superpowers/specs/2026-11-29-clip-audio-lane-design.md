# Editing the sound of the clips in the editor

Date: 2026-11-29. Status: draft, waiting for approval. Size: a project (plan schema, planner, renderer, server, editor).

## Intent

The render already plays the original sound of the clips where the plan says so, but the editor neither shows that sound
nor lets the user change it. The user wants to **see the sound of each clip and adjust it apart from the picture**:
its volume, a fade-in and a fade-out with their durations, and which stretch of the clip is heard. The sound **belongs
to its clip**: moving the clip moves its sound, removing it removes its sound.

## Goals

- A "Video audio" lane on the timeline, between "Photos and videos" and "Music", as in the mockup: under every video
  clip the waveform of its source; the stretch that is heard is drawn in color with its fades, the rest dimmed.
- For each video clip, **one heard stretch at most**, with `volume` (0 to 1.5), `fade_in` and `fade_out` (seconds).
- The sound is edited apart from the picture: the stretch's edges, volume and fades change without touching the clip's
  trim, effects or position, and the other way round the sound follows every edit of the clip.
- The render, the full preview and the per-clip preview play what the lane shows.

## Non-goals

- Several heard stretches in one clip (decided by the user: one per clip; two moments of the same video are the
  workaround, since the editor cannot split a clip).
- Moving the sound against its picture (no slip or offset): the stretch is always on the same seconds of the video.
- Volume curves or keyframes, loudness normalization or level matching between clips.
- Sound for photos; controls for the music ducking (its levels stay `RenderConfig` fields).
- Real-time mixing of clip sound and music in the editor: the full preview stays the place where both are heard.

## Anti-goals

- Sound that drifts from its picture after any edit (move, trim, merge, remove, undo).
- A user's sound edit lost silently: by a regeneration without backup, by a migration, or by an edit of the clip.
- A plan without heard sound rendering differently from today.

## Approaches

| Approach | Trade-off |
| --- | --- |
| **A. The sound inside the clip (chosen by the user)** | Each video element carries its own `audio`, in seconds of its source. Moving, removing and undoing need nothing: the sound travels with the element. A trim only cuts the stretch to the new edges. Across a dissolve each clip keeps its own volume and fades. Costs a new schema (4) with migration of v3 plans, and changes in planner, renderer, server and editor, including the range-following code just written (`followClips`), which goes away. |
| B. Timeline ranges with fades | Adds `fade_in`/`fade_out` to today's `audio.ranges`, split so that each range covers one clip. Less change to the planner and the schema, but the "one range, one clip" rule must be enforced everywhere, `followClips` must also carry the fades when it cuts and merges ranges, and two ranges still cannot overlap across a dissolve. |

A fully free audio track was rejected: the user wants the sound to follow its clip, which is what A gives by construction.

## Data model: schema 4

- `schema_version: 4`. The plan-level `audio` block is **removed**. A video element may have:

  ```json
  "audio": { "start": 12.0, "end": 17.5, "volume": 0.8, "fade_in": 0.5, "fade_out": 1.0, "origin": "user" }
  ```

  `start` and `end` are seconds of the **source**, inside the clip's `[start, end]`. No `audio` key: the clip is silent.
  `fade_in` and `fade_out` default to 0; `origin: planner|user`, default `planner`. Photos never have it (rejected, code 2).
- **Rules** (`plan_rules`, checked on save and given to the editor as limits next to the plan, as today):
  inside the clip's extent; `volume` from 0 to 1.5 (step 0.1 for the user); `fade_in + fade_out <= end - start`;
  a stretch of the user lasts at least 0.5 s (`AUDIO_MIN_RANGE_SECONDS`).
- **Migration v3 → v4**, when the plan is read: each timeline range is laid on the clips under it with the plan's own
  layout (`plan_layout`, the same mapping the renderer uses today in `_on_clip`) and converted to source seconds. A clip
  under several ranges gets **one stretch from the first to the last**, with the highest volume among them. `origin`
  is `user` if any of them was. Fades 0. Stretches under 0.5 s that come from `planner` ranges are dropped. A v1 or v2
  plan has no sound, as today. The plan is written as v4 at the next save.
- **Regeneration backup**: an element `audio` with `origin: user` counts as a user edit (today: a range with
  `origin: user`).

## Behavior

### Render (full and preview)

- Each video clip with `audio` is heard from `audio.start` to `audio.end` of its source, wherever the final layout puts
  it (a skipped clip takes its sound with it).
- The gain of a clip = the envelope of its picture (dissolves and fades of the video, as today) × `volume` × its own
  fade-in and fade-out. **Builder's choice made in this design:** the picture still shapes the sound, so a dissolve is a
  crossfade without setting it twice. The 0.1 s anti-click edge stays as a floor: the effective fade is
  `max(fade, clip_audio_edge_seconds)`.
- Music ducking, limiter, the `clip_audio` report block (now counting the clips with sound instead of ranges) and the
  rule "no heard sound → same final FFmpeg command as today" do not change.

### Planner

- For each video clip with interesting sound (section 5b of `SPEC.md`), one stretch from the first to the last
  interesting segment inside the clip, volume 1, fades 0, `origin: planner`. Under 0.5 s: no stretch.

### Editor: the "Video audio" lane

```text
Foto e video   [ F 3,5 ][ V 7,7          ][ V 8,0        ]
Audio video             [░▁/▆▇▆▅▆▇\░░░░░░][░░░░░░░░░░░░░░]   colored = heard, ░ = silent
Musica         [brano.mp3 ▆▅▆▇▆▅▆▇▆▅▆▇▆▅▆▇▆▅▆▇▆▅▆▇▆▅▆▇▆▅▆]
```

- Under every video clip: the waveform of its source between the clip's `start` and `end`. The heard stretch in color,
  with its fades drawn as ramps; the rest dimmed. Photos: nothing. A clip whose file has no audio stream: "Senza audio",
  no controls. While the waveform loads, or if it fails, the stretch is drawn as a plain bar and the controls still work.
- **Select** the sound of a clip with a click on the lane: a selection of its own kind, distinct from the clip.
- **Edges**: with the sound selected, two handles at the start and end of the stretch, dragged inside the clip; arrows
  ±0.1 s (Shift ±1 s), as the other handles.
- **Detail panel** for the selected sound: the waveform, "Volume" (0–150 %, step 10 %), "Fade-in" and "Fade-out" sliders
  (0 up to the free length, step 0.1 s), start and end; "Disattiva audio" (also the Delete key), with the usual
  "Element removed · Undo" notice. On a silent clip: "Attiva audio", which makes the whole clip heard at volume 1.
- **Following the clip**: move and remove need nothing. A **trim** cuts the stretch to the new edges; an edge that was at
  the edge of the clip follows the new edge (the rule of today); the fades shrink to fit; a stretch left under 0.5 s is
  removed with the notice. **Merging** two moments: if both had sound, one stretch from the start of the first to the
  end of the second, with the volume and fade-in of the first and the fade-out of the second; if one had sound, it is
  kept as it is. A clip added by the user is silent (as today); "Attiva audio" turns it on.
- Every change is one step of undo/redo; a drag or a slider is one step, as the rest.

### Server

- **Waveform of a video's sound**: `GET /projects/{p}/sound/{media}`, the peaks of the whole source (cached in
  `ui/waveforms/`, same JSON as the music, made by the same `media.waveform` code). Resolution in peaks per second
  (about 10/s, capped) instead of a fixed 800, so a short clip of a long video still shows a shape. 404 for a photo,
  a 422 code for a file without sound.
- **Catalog**: `has_audio` of each video (from `candidates.json`, `files[].has_audio`), so the lane knows "Senza audio"
  without asking for the waveform.
- **Per-clip preview with sound**: `/clip/{element}` today is made with `-an`. It gains the clip's sound with its stretch,
  volume and fades (no music, no picture envelope); its cache signature includes the `audio` block, so a change makes a
  new preview (reloaded 600 ms after the last change, as today).
- The save no longer cuts ranges at the video end (`clip_ranges` in `server.py`): a stretch lives in source seconds and
  cannot pass the video.

## What changes, by part

| Part | Change |
| --- | --- |
| `planning/edit_plan.py` | schema 4, `ClipAudio` on `PlanElement`, parsing, v3 → v4 migration, `AudioPlan` and `AudioRange` removed |
| `planning/plan_rules.py` | per-clip audio checks and limits |
| `planning/edit_planner.py` | `_audio_plan` writes per-clip stretches |
| `rendering/clip_audio.py`, `renderer.py` | pieces from the clips' stretches, user fades in the gain; `clip_ranges` and `_on_clip` go |
| `editor/server.py`, `editor/media.py`, `editor/catalog.py` | sound waveform endpoint, `has_audio`, clip preview with sound |
| `frontend/src/api/types.ts`, `lib/planEdit.ts` | element `audio`, trim and merge rules; `followClips` goes |
| `frontend/src/components/Timeline.tsx`, `DetailPanel.tsx`, `lib/selection.ts`, `i18n/it.ts` | the lane, the selection, the detail section, the texts |
| Fixtures and tests | `tests/fixtures/editor/*.json`, unit tests, `npm test`, a new e2e spec on the synthetic vacation |
| Docs | `SPEC.md` 5b, 7, 8; `UI-SPEC.md` 8, 9, 10, 12, 13, D5; `CHANGELOG.md`; the `*.it.md` files |

## Checks

- Migration v3 → v4 on hand-written plans: a range over two clips, one across a dissolve, one past the end, two ranges
  on one clip; the render of a migrated plan hears the same seconds as before (within a frame).
- Render on synthetic clips with a different tone each: volume, fades, a dissolve between two clips with different
  volumes, a skipped clip, a clip without audio stream; a plan without sound gives today's final command.
- `plan_rules`: every limit at its edges. Planner: a clip with interesting sound gets one stretch.
- Editor unit tests: trim, merge, remove, undo with sound; e2e: select the sound, drag an edge, change volume and fades,
  disable and enable, move the clip and see the sound follow, save and reload.
- The e2e vacation (`frontend/e2e/make_media.py`, `populate_vacation`) has videos without sound today: at least one of
  them gets a tone (`make_video(..., audio=True)` exists). The script leaves existing files alone, so the README of the
  tests says to delete `dev-media/e2e-vacation` once to regenerate it.
- Whole suites in the containers (`pytest`, `npm run check`, `npm test`, e2e), as every step requires.

How it sounds on real videos is the user's trial.

## Left to the builder

- Splitting the work into steps and their order (the backend first is the natural one: the editor needs the schema).
- Exact peaks resolution and cap, the lane's height and colors within the style tokens of `UI-SPEC.md`.
- How the handle and slider code of the music lane and the photo durations is reused for the sound.

## Before starting

The branch `bugfix/unchanged_audio_ranges` is merged into `develop` first: this work replaces its `followClips`, and the
v3 → v4 migration needs the v3 plans it produces.
