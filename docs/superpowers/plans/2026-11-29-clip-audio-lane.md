# Clip Audio Lane Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every video clip owns its sound (one heard stretch with volume and fades), the editor shows it in a "Video
audio" lane and edits it apart from the picture, and the render plays exactly that.

**Architecture:** Plan schema 4 moves the sound from the plan-level `audio.ranges` (timeline seconds) into each video
element (`audio`, source seconds); v3 plans are migrated on read. The planner, `plan_rules`, the renderer's clip track
and the server read the element's `audio`; the editor gains a pure `soundEdit.ts` module, a selection kind, a lane in
`Timeline.tsx` and a section in `DetailPanel.tsx`. Moving and removing need no code: the sound travels with the element.

**Tech Stack:** Python 3.12, NumPy, FFmpeg 5.1, pytest; React + TypeScript (esbuild, `node --test`), Playwright.

**Spec:** `docs/superpowers/specs/2026-11-29-clip-audio-lane-design.md`

## Global Constraints

- Everything runs in containers; nothing on the host. Python: `docker compose run --rm -T dev pytest ...`. Client:
  `docker compose run --rm -T ui-dev npm run check` and `... ui-dev npm test`. E2E: see `CLAUDE.md` "Commands".
- Synthetic media only (`dev-media`, `tests/render_fakes.py`, `populate_vacation`). Never real media.
- Claude does not commit or push: each task ends with a **proposed** commit message for the user
  (`<type>(<scope>): <subject>`, at most 50 characters).
- Everything in English in the files, except the Italian values of `frontend/src/i18n/it.ts`.
- Values: `volume` 0 to `AUDIO_MAX_VOLUME = 1.5`, user step 0.1; a user stretch lasts at least
  `AUDIO_MIN_RANGE_SECONDS = 0.5`; `fade_in + fade_out <= end - start`; fade step 0.1 s; render anti-click floor
  `clip_audio_edge_seconds` (0.1) as `max(fade, edge)`.
- A plan where nothing is heard renders with today's final FFmpeg command.
- Precondition: `bugfix/unchanged_audio_ranges` is merged into `develop` and the work branch starts from there
  (created by the user).
- A step is done only when the whole suite passes. Tasks 1–3 are one step (the Python model change breaks its
  consumers until Task 3), Task 4 one step, Tasks 5–7 one step, Task 8 one step. Report after each step: tested / run
  but not tested / not verified.

## Review Focus

1. A v3 range across a dissolve between two clips: after migration both clips have a stretch and the render hears the
   same seconds as before, within a frame (tests in Tasks 1 and 3).
2. A trim that leaves a stretch under 0.5 s: the sound goes, the "removed" notice appears, Undo brings it back (Task 5).
3. A hand-edited v4 plan with a stretch outside its clip, or fades longer than the stretch, or `audio` on a photo: a
   clear error with the path `elements[i].audio` (Tasks 1 and 2).
4. A clip with `audio` whose file has no audio stream: silent in the render, its per-clip preview is made without sound,
   no failure (Tasks 3 and 4).
5. The waveform of a long video (20 min): the peaks are capped, and a 4 s clip of it still has at least 10 bars
   (Task 4).

---

## Step A1 — model, rules, planner, renderer (Tasks 1–3)

### Task 1: Schema 4 and the v3 → v4 migration

**Files:**
- Modify: `vacation_memories/planning/edit_plan.py`
- Test: `tests/test_edit_plan.py`

**Interfaces:**
- Produces:
  - `SCHEMA_VERSION = 4`, `RANGES_SCHEMA_VERSION = 3` (the last with `audio.ranges`), `SUPPORTED_VERSIONS = (1, 2, 3, 4)`.
  - `@dataclass(frozen=True) class ClipAudio: start: float; end: float; volume: float = 1.0; fade_in: float = 0.0;
    fade_out: float = 0.0; origin: str = PLANNER`, property `length`, `to_dict()` with all six keys.
  - `PlanElement.audio: ClipAudio | None = None`; `to_dict()` writes `"audio"` only when not None.
  - `EditPlan.audio`, `AudioPlan` and `AudioRange` are removed. The v3 range parsing stays private (`_v3_ranges`).
  - `has_user_edits(plan)` is true when any element has `audio.origin == USER`.

- [ ] **Step 1: Write the failing tests** in `tests/test_edit_plan.py`, replacing the v3 `audio` block tests:

```python
def test_a_clip_carries_its_sound_and_writes_it_back():
    data = valid()  # the file's helper; index 1 stands for its first video element (adapt to where it is)
    data["elements"][1]["audio"] = {"start": 3.0, "end": 6.5, "volume": 0.8, "fade_in": 0.5, "fade_out": 1.0, "origin": "user"}
    plan = plan_from_dict(data)
    assert plan.elements[1].audio == ClipAudio(3.0, 6.5, 0.8, 0.5, 1.0, "user")
    assert plan.to_dict()["elements"][1]["audio"] == data["elements"][1]["audio"]
    assert "audio" not in plan.to_dict()

def test_sound_on_a_photo_is_rejected():
    data = valid()
    data["elements"][0]["audio"] = {"start": 0, "end": 1}  # element 0 is a photo
    with pytest.raises(PlanError, match=r"elements\[0\].*'audio'"):
        plan_from_dict(data)

def test_a_v3_range_over_two_clips_becomes_one_stretch_in_each():
    # two clips of 4 s (sources a.mp4 10-14, b.mp4 0-4), cut between them; range 2-6 of the timeline
    plan = plan_from_dict(v3_plan(ranges=[{"start": 2, "end": 6, "volume": 0.7, "origin": "user"}]))
    a, b = plan.elements
    assert (a.audio.start, a.audio.end, a.audio.volume, a.audio.origin) == (12.0, 14.0, 0.7, "user")
    assert (b.audio.start, b.audio.end) == (0.0, 2.0)
    assert plan.schema_version == SCHEMA_VERSION

def test_a_v3_range_across_a_dissolve_reaches_both_clips():
    plan = plan_from_dict(v3_plan(dissolve=1.0, ranges=[{"start": 2.5, "end": 3.5}]))  # overlap is 3-4 of the timeline
    assert all(element.audio is not None for element in plan.elements)

def test_two_v3_ranges_on_one_clip_join_with_the_highest_volume():
    plan = plan_from_dict(v3_plan(ranges=[{"start": 0.5, "end": 1.5, "volume": 0.4},
                                          {"start": 2.5, "end": 3.5, "volume": 0.9}]))
    assert plan.elements[0].audio == ClipAudio(10.5, 13.5, 0.9)

def test_a_short_planner_piece_is_dropped_by_the_migration():
    plan = plan_from_dict(v3_plan(ranges=[{"start": 3.8, "end": 4.6}]))  # 0.2 s on the first clip, 0.6 s on the second
    assert plan.elements[0].audio is None and plan.elements[1].audio == ClipAudio(0.0, 0.6)

def test_a_v4_plan_rejects_the_plan_level_audio_block():
    data = valid()
    data["audio"] = {"ranges": []}
    with pytest.raises(PlanError, match="audio"):
        plan_from_dict(data)

def test_user_sound_is_a_user_edit():
    ...  # an element with ClipAudio(..., origin=USER) → has_user_edits is True; origin PLANNER → False
```

`v3_plan(ranges, dissolve=0.0)` is a new helper in the test file: schema 3, fps 30, two video elements of 4 s
(`a.mp4` 10–14, `b.mp4` 0–4), the dissolve as an effect of the second.

- [ ] **Step 2: Run** `docker compose run --rm -T dev pytest tests/test_edit_plan.py -q` — the new tests FAIL.

- [ ] **Step 3: Implement** in `edit_plan.py`:
  - element keys: `_ELEMENT_KEYS | {"audio"}` only when `version == SCHEMA_VERSION`; plan keys for 4 = the v2 keys
    (no `audio`), for 3 = v2 keys + `audio`.
  - `_clip_audio(data, where) -> ClipAudio | None`: object with only the six keys, `start` and `end` required,
    `end > start`, numbers ≥ 0, `origin` via `_origin`. Errors name `"{where}: 'audio'..."`. A photo with `audio`
    is a `PlanError` with `{where}`.
  - `_migrate_sound(elements, ranges, fps) -> list[PlanElement]`: lays the ranges on `plan_layout` with
    `TransitionRules()` (shortcut: the default rules, not the configured ones; a different dissolve limit moves a
    migrated stretch by at most a few frames, upgrade if a user reports it). For each video element, every range
    overlapping its placement by more than 1 ms gives the source interval
    `element.start + (max(range.start, clip_start) - clip_start)` to `element.start + (min(range.end, clip_end) - clip_start)`;
    the intervals on one clip join from the first to the last, `volume` = max, `origin` = `user` if any was;
    a `planner` result under 0.5 s is dropped. Values rounded to 6 decimals.
  - Update the module docstring (schema 4, v3 migrated).

- [ ] **Step 4: Run** the same command — PASS. Other suites still fail until Task 3; that is expected in this step.

### Task 2: The rules of the sound

**Files:**
- Modify: `vacation_memories/planning/plan_rules.py`
- Test: `tests/test_plan_rules.py`

**Interfaces:**
- Consumes: `ClipAudio`, `PlanElement.audio` (Task 1).
- Produces: `PlanLimits.to_dict()["audio"] == {"max_volume": 1.5, "min_length": 0.5, "step": 0.1}`
  (constant, always present). `check_plan` reports at path `elements[i].audio`.

- [ ] **Step 1: Write the failing tests**, replacing the `with_sound` range tests:

```python
@pytest.mark.parametrize("audio, message", [
    (ClipAudio(1.0, 3.0), None),                                       # clip is 0-4 of its source
    (ClipAudio(-0.5, 3.0), "the sound stays inside its clip (0-4 s of the video)"),
    (ClipAudio(1.0, 4.5), "the sound stays inside its clip (0-4 s of the video)"),
    (ClipAudio(1.0, 3.0, volume=1.6), "the volume is at most 1.5, got 1.6"),
    (ClipAudio(1.0, 3.0, fade_in=1.5, fade_out=1.0), "the fades last at most the sound, 2 s"),
    (ClipAudio(1.0, 1.3, origin=USER), "the sound lasts at least 0.5 s"),
    (ClipAudio(1.0, 1.3), None),                                       # the planner's short stretch is not checked
])
def test_the_sound_of_a_clip(audio, message):
    expected = [] if message is None else [f"elements[0].audio: {message}"]
    assert problems(plan_of(replace(moment(0, 4), audio=audio))) == expected

def test_the_limits_carry_the_sound_constants():
    assert plan_limits(plan_of(moment(0, 4)), RULES).to_dict()["audio"] == {"max_volume": 1.5, "min_length": 0.5, "step": 0.1}
```

(`problems`, `plan_of`, `moment`, `RULES` are the file's existing helpers; `with_sound` goes.)

- [ ] **Step 2: Run** `docker compose run --rm -T dev pytest tests/test_plan_rules.py -q` — FAIL.
- [ ] **Step 3: Implement** `_check_audio(plan, violations)` per element (tolerance `TOLERANCE`), drop the range checks,
  add `"audio"` to `PlanLimits.to_dict()`.
- [ ] **Step 4: Run** — PASS.

### Task 3: Planner and renderer read the clip's sound

**Files:**
- Modify: `vacation_memories/planning/edit_planner.py` (`_audio_plan`, the report at ~941), `vacation_memories/pipeline.py:431-432`
- Modify: `vacation_memories/rendering/clip_audio.py`, `vacation_memories/rendering/renderer.py` (`_sound_of_clips`)
- Modify: `vacation_memories/editor/server.py:47,59,332-335` (the save no longer cuts ranges)
- Modify: `scripts/test-docker.sh:790` (`schema_version == 4`)
- Test: `tests/test_edit_planner.py`, `tests/test_pipeline.py`, `tests/test_clip_audio.py`, `tests/test_render_clip_audio.py`,
  `tests/test_editor_api.py`, `tests/test_editor_fixtures.py` and the fixtures

**Interfaces:**
- Consumes: `ClipAudio` (Task 1).
- Produces:
  - planner: `_with_sound(plan: EditPlan) -> EditPlan`, one `ClipAudio(first, last)` per clip with interesting sound
    (volume 1, fades 0, `planner`), none under 0.5 s; report keys `audio_clips: int` and `audio_seconds: float`
    (replacing `audio_ranges`); `pipeline.py` prints `sound of the clips: {n} clip(s), {s:.1f} s`.
  - `plan_pieces(elements, layout, fades, *, rate: int, edge: float) -> list[Piece]` (no `ranges`, no `planned`);
    `clip_ranges` and `_on_clip` are deleted. `Piece` keeps its fields (`volume` = the clip's).
  - render report `clip_audio = {"clips": int, "heard_seconds": float, "failed": list[str]}` or `None` when no element
    has `audio`.

- [ ] **Step 1: Write the failing tests.**
  - `test_clip_audio.py`: `pieces_of(elements, *, fades=None, edge=0.0)` loses `*ranges` (the sound is on the elements,
    `video_element(..., audio=ClipAudio(...))` through its `**extra`); `two_clips(first=None, second=None, dissolve=0.0)`
    takes the two `ClipAudio`. Keep every existing case,
    re-expressed (one clip heard 2.5–3.5 of the timeline = `ClipAudio(source+0.5, source+1.5)`), and add:

```python
def test_the_user_fades_shape_the_gain():
    (piece,) = pieces_of([video_element("a.mp4", 0, 4, audio=ClipAudio(0, 4, fade_in=1.0, fade_out=0.5))])
    assert piece.gain[RATE // 2] == pytest.approx(0.5, abs=0.01)           # halfway through the fade-in
    assert piece.gain[2 * RATE] == pytest.approx(1.0)
    assert piece.gain[int(3.75 * RATE)] == pytest.approx(0.5, abs=0.01)    # halfway through the fade-out

def test_a_fade_shorter_than_the_edge_uses_the_edge():
    (piece,) = pieces_of([video_element("a.mp4", 0, 4, audio=ClipAudio(0, 4))], edge=0.1)
    assert piece.gain[0] == 0 and piece.gain[int(0.1 * RATE)] == pytest.approx(1.0, abs=0.01)

def test_two_clips_across_a_dissolve_keep_their_own_volume():
    first, second = pieces_of(two_clips(dissolve=0.5, first=ClipAudio(0, 3, volume=0.5), second=ClipAudio(0, 3)))
    assert first.volume == 0.5 and second.volume == 1.0
```

  - `test_render_clip_audio.py`: the same scenarios with `audio` on the elements instead of `sound(AudioRange(...))`;
    plus a migrated v3 plan file rendered: the tone of each clip is heard at the same seconds as with the v3 ranges
    (Review Focus 1); plus a clip with `audio` whose source has no audio stream renders and is silent (Review Focus 4).
  - `test_edit_planner.py` (~576-628) and `test_pipeline.py` (226, 271, 328): stretches on the elements, report keys,
    `schema_version == 4`.
  - `test_editor_api.py` (142, 244, 250): `schema_version == 4`.

- [ ] **Step 2: Run** the touched files — FAIL.
- [ ] **Step 3: Implement.** In `plan_pieces` the gain is `picture × volume × ramp`, where
  `ramp(t) = min(1, (t - a) / max(fade_in, edge), (b - t) / max(fade_out, edge))` over the stretch `[a, b]` placed at
  `placement.start + (audio.start - element.start)`. Rename `tests/fixtures/editor/plan_v3.json` to `plan_v4.json`
  (update `PLAN_FIXTURES` and line 167) and regenerate:
  `docker compose run --rm -T dev python tests/test_editor_fixtures.py --write`.
- [ ] **Step 4: Run the whole suite** `docker compose run --rm -T dev pytest -q` — all PASS (Step A1 closes here).
- [ ] **Step 5: Propose commits** (the user commits):
  `feat(plan): move the clip sound into the clips` (Tasks 1–2),
  `feat(render): play each clip's own sound` (Task 3).

---

## Step A2 — server (Task 4)

### Task 4: Waveform of a video, `has_audio`, per-clip preview with sound

**Files:**
- Modify: `vacation_memories/editor/media.py` (`waveform`, `clip_preview`), `vacation_memories/editor/server.py`
  (`sound` app method and route), `vacation_memories/editor/catalog.py:81-85`
- Test: `tests/test_editor_media.py`, `tests/test_editor_api.py`, fixtures (`catalog.json`)

**Interfaces:**
- Produces:
  - `media.waveform(workdir, track, runner, buckets=WAVEFORM_BUCKETS, *, per_second: float | None = None) -> Path`;
    with `per_second`, buckets = `min(SOUND_MAX_BUCKETS, max(1, ceil(duration * per_second)))`, `SOUND_PEAKS_PER_SECOND = 10`,
    `SOUND_MAX_BUCKETS = 12000`; the cache signature includes the mode. A file without audio → `ApiError(422, "no_sound", ...)`.
  - `GET /api/projects/{p}/sound/{media}` → the `Waveform` JSON (`{duration, peaks}`), 404 `media` for an unknown id or a
    photo, 422 `no_sound`.
  - catalog videos gain `"has_audio": bool | None` (from `files[path]["has_audio"]`).
  - `clip_preview` encodes the element's sound when it has `audio` and its source has an audio stream; otherwise `-an`
    as today. The signature string adds `json.dumps(element.audio.to_dict() if element.audio else None)`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_the_sound_of_a_long_video_is_capped_and_a_short_clip_still_has_bars(tmp_path):
    ...  # a 1200 s synthetic video with a tone (low resolution, 1 fps): peaks ≤ 12000, and peaks per 4 s ≥ 10

def test_a_video_without_sound_answers_no_sound(...): ...       # 422, code "no_sound"
def test_the_sound_route_rejects_a_photo_and_an_unknown_id(...): ...   # 404 "media"
def test_the_catalog_says_which_videos_have_sound(...): ...     # has_audio True / False

def test_the_preview_of_a_clip_plays_its_sound_with_volume_and_fades(tmp_path):
    ...  # element 0-4 s with ClipAudio(1, 3, volume=0.5, fade_in=0.5): probe has an audio stream; the RMS in 0-0.9 s
         # is ~0, in 1.6-2.4 s it is about half the source's
def test_a_changed_sound_makes_a_new_preview(...): ...          # different file name after changing volume
def test_a_clip_with_audio_on_a_silent_file_has_a_preview_without_sound(...): ...   # Review Focus 4
```

- [ ] **Step 2: Run** `docker compose run --rm -T dev pytest tests/test_editor_media.py tests/test_editor_api.py -q` — FAIL.
- [ ] **Step 3: Implement.** The preview's audio filter, with `a = audio.start - element.start`, `b = audio.end - element.start`,
  `fi = max(fade_in, 0.1)`, `fo = max(fade_out, 0.1)`, `V = volume`:
  `-af "volume='if(between(t,a,b),V*min(1,min((t-a)/fi,(b-t)/fo)),0)':eval=frame" -c:a aac -b:a 96k -ac 2`.
  The source's audio stream is checked with `probe(source, runner).audio`.
  Regenerate the fixtures (`python tests/test_editor_fixtures.py --write`).
- [ ] **Step 4: Run the whole suite** — PASS (Step A2 closes here).
- [ ] **Step 5: Propose commit:** `feat(editor): serve the sound of the videos`.

---

## Step A3 — the editor (Tasks 5–7)

### Task 5: Types and the pure edits of the sound

**Files:**
- Modify: `frontend/src/api/types.ts` (`ClipAudio`, `PlanElement.audio?`, `Plan.schema_version: 4`, no `AudioPlan`,
  `PlanLimits.audio`, `CatalogVideo.has_audio`), `frontend/src/api/client.ts` (`sound(id, media)`)
- Create: `frontend/src/lib/soundEdit.ts`
- Modify: `frontend/src/lib/planEdit.ts` (delete `followClips` and its use in `conclude`; `setMomentEdge` and
  `mergeElements` handle the sound)
- Test: `frontend/test/soundEdit.test.ts` (new), `frontend/test/planEdit.test.ts`, `frontend/test/scenarios.ts`,
  `frontend/test/shapes.ts` (`schema_version: oneOf(4)`, element `audio`), `frontend/test/types.test.ts`

**Interfaces:**
- Consumes: the API of Tasks 2 and 4.
- Produces (`soundEdit.ts`, every edit returns the plan unchanged when nothing changes and sets `origin: "user"`):
  - `enableSound(plan: Plan, id: string): Plan` — the whole clip, volume 1, fades 0.
  - `disableSound(plan: Plan, id: string): Plan`
  - `setSoundEdge(plan: Plan, id: string, edge: "start" | "end", value: number, limits: SoundLimits): Plan` — snapped to
    0.1, inside the clip, at least `min_length`, fades shrunk to fit.
  - `setSoundVolume(plan, id, volume: number, limits: SoundLimits): Plan` — snapped to `step`, clamped to `[0, max_volume]`.
  - `setSoundFade(plan, id, which: "in" | "out", seconds: number): Plan` — snapped to 0.1, at most `length - other fade`.
  - `fitSound(before: PlanElement, after: PlanElement, minLength: number): PlanElement` — after a trim: the stretch cut to
    `[after.start, after.end]`; an edge that was within `EDGE_SECONDS` (0.05) of the old clip edge follows the new edge;
    fades clamped (`fade_in` first, then `fade_out` to the rest); under `minLength` → no `audio`.
  - `lostSound(before: Plan, after: Plan): number` — clips still in the plan that had sound and lost it.
  - `type SoundLimits = PlanLimits["audio"]`.
- `mergeElements`: both with sound → `{start: first.audio.start, end: second.audio.end, volume: first's,
  fade_in: first's, fade_out: second's, origin: "user"}`; one with sound → kept unchanged.

- [ ] **Step 1: Write the failing tests** (`node --test` style of the existing files):

```ts
test("a trim keeps the sound on its seconds and follows an edge it reached", () => {
  // clip 10-20, sound 10-15 → trim start to 12: sound 12-15; trim end to 18 with sound 15-20: sound 15-18
});
test("a trim that leaves less than half a second takes the sound away, and lostSound counts it", () => { ... });
test("the fades shrink when the stretch gets shorter", () => {
  // sound 0-4, fade_in 1.5, fade_out 2 → trimmed to 0-3: fade_in 1.5, fade_out 1.5
});
test("merging two clips with sound joins them; with one, it stays as it was", () => { ... });
test("moving and removing a clip need nothing: the sound is in the element", () => { ... });
test("the volume is snapped to a tenth and kept within 0 and 1.5", () => {
  // setSoundVolume(..., 1.73) → 1.7; 2 → 1.5; -1 → 0
});
test("a fade cannot pass the other one", () => { ... });
test("enable gives the whole clip at volume 1; disable takes it away", () => { ... });
```

  In `scenarios.ts` replace the range scenarios with: "lower the sound of a clip", "fade the sound of a clip",
  "trim a clip with sound", "merge two clips with sound", "enable the sound of a silent clip".

- [ ] **Step 2: Run** `docker compose run --rm -T ui-dev npm test` — FAIL.
- [ ] **Step 3: Implement** the module and the `planEdit.ts` changes.
- [ ] **Step 4: Regenerate** the shared file and check it on both sides:
  `docker compose run --rm -T -e VM_UPDATE_FIXTURES=1 ui-dev npm test -- scenarios`, then
  `docker compose run --rm -T dev pytest tests/test_editor_edits.py -q` (the server accepts every edited plan) — PASS.
- [ ] **Step 5: Run** `docker compose run --rm -T ui-dev npm run check` and `npm test` — PASS.

### Task 6: The lane and the Detail panel

**Files:**
- Modify: `frontend/src/lib/selection.ts` (`| { kind: "sound"; element: string }`)
- Modify: `frontend/src/components/editing.ts` (`EditActions`: `enableSound(id)`, `disableSound(id)`,
  `setSoundEdge(id, edge, value)`, `setSoundVolume(id, volume)`, `setSoundFade(id, which, seconds)`)
- Modify: `frontend/src/screens/EditorScreen.tsx` (the actions through the history, `seal()` at the end of a gesture as
  the other sliders; the "removed" notice when `lostSound > 0`, next to `lostEffects`; a `sounds` map of `Waveform | null`
  keyed by media id, loaded for the videos in the plan; Delete on a `sound` selection = `disableSound`)
- Modify: `frontend/src/components/Timeline.tsx` (lane `lane--sound` between clips and music, label
  `timeline.lane.sound`), `frontend/src/components/DetailPanel.tsx` (`case "sound"`: `SoundDetail`),
  `frontend/src/styles.css` (labels rows `28px 90px 44px 52px`, `.lane--sound { height: 44px; }`, heard and dimmed
  colors from the existing tokens), `frontend/src/i18n/it.ts`
- Test: `frontend/test/a11y.test.tsx`, `frontend/test/flow.test.ts`, `frontend/test/style.test.ts`, `frontend/test/i18n.test.ts`

**Interfaces:**
- Consumes: Task 5 (`soundEdit.ts`, `api.sound`, `CatalogVideo.has_audio`), `WaveformBars` and `peaksBetween` of
  `Timeline.tsx`, the handle component `Handle.tsx`.
- Lane, per video clip at the clip's x and width: the waveform peaks between `element.start` and `element.end`; the stretch
  `[audio.start, audio.end]` in color with fade ramps, the rest dimmed; `has_audio === false` → text "Senza audio", not
  clickable; waveform loading or failed → a plain bar, controls still active. With the sound selected: two `Handle`s
  (drag and arrows ±0.1 s, Shift ±1 s), as the photo handles.
- `SoundDetail`: waveform of the clip, sliders "Volume" (shown as %, 0–150, step 10), "Fade-in", "Fade-out"
  (0 up to the free length, step 0.1 s), start and end as text, "Disattiva audio"; on a silent clip, "Attiva audio".
- Italian texts (new keys, values in Italian): `timeline.lane.sound` "Audio video", `timeline.soundLane`,
  `sound.none` "Senza audio", `sound.enable` "Attiva audio", `sound.disable` "Disattiva audio", `sound.volume` "Volume",
  `sound.fadeIn` "Fade-in", `sound.fadeOut` "Fade-out", `sound.help` (one line: the sound follows its clip, the
  dissolves and fades of the picture apply to it too), `detail.kind.sound` "Audio della clip".

- [ ] **Step 1: Write the failing tests:** a11y — `SoundDetail` and the lane rendered on fixture data have labelled
  controls and no text under 12 px; flow — selecting the sound of a clip and pressing Delete disables it in one history
  step, Undo restores it; style — the new colors keep the contrast of the tokens.
- [ ] **Step 2: Run** `docker compose run --rm -T ui-dev npm test` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm run check` and `npm test` — PASS.

### Task 7: Browser tests on a vacation with sound

**Files:**
- Modify: `vacation_memories/evaluate/synthetic_media.py` (`populate_vacation`: a keyword `video_audio: bool = False`
  passed to `make_video(..., audio=...)`), `frontend/e2e/make_media.py` (`video_audio=True`; docstring: delete
  `dev-media/e2e-vacation` once to regenerate it)
- Create: `frontend/e2e/tests/sound.spec.ts`
- Test: `tests/test_synthetic_media.py` (the keyword gives videos an audio stream)

- [ ] **Step 1: Write** `sound.spec.ts`, each test saving and checking the plan through `request` as the other specs do:
  1. the lane shows the sound of a clip with sound; clicking it selects it and the Detail panel shows "Audio della clip";
  2. dragging the end handle shortens the stretch; the saved plan has the new `audio.end` and `origin: "user"`;
  3. volume 50 % and fade-in 1 s are saved as `0.5` and `1`;
  4. "Disattiva audio" then "Attiva audio": the saved plan loses then regains `audio` over the whole clip;
  5. moving the clip to another slot keeps its `audio` unchanged in the saved plan;
  6. the per-clip preview of a clip with sound has an audio track (the `<video>` element reports
     `mozHasAudio`/`webkitAudioDecodedByteCount > 0` after playing, or the response is probed by the test through `request`).
- [ ] **Step 2: Run** `docker compose run --rm -T dev python frontend/e2e/make_media.py` (after deleting
  `dev-media/e2e-vacation`), `docker compose build editor`, then
  `MUSIC_DIR=./dev-media/e2e-music docker compose run --rm -T e2e npm test` and `docker compose run --rm -T e2e npm run check`
  — all PASS, the old specs included; `docker compose stop editor nginx`.
- [ ] **Step 3: Run the whole Python suite** — PASS (Step A3 closes here).
- [ ] **Step 4: Propose commits:** `feat(ui): edit the sound of the clips` (Tasks 5–6),
  `test(e2e): add clip sound tests` (Task 7).

---

## Step A4 — documentation (Task 8)

### Task 8: Specs, changelog, Italian files, Docker test

**Files:**
- Modify: `SPEC.md` (5b "In the plan", 7, 8 "Sound of the clips"), `UI-SPEC.md` (8 table and notes: schema 4 and the
  migration; 9: the `sound` route; 10: the timeline is as tall as the mockup, lane included; 12: the "Video audio" lane;
  13: the sound detail; D5 updated), `SPEC.it.md`, `UI-SPEC.it.md`, `CHANGELOG.md` (`[Unreleased]`: the lane, schema 4,
  the per-clip preview with sound; the line "The editor has no control over the stretches yet" goes), `README.md` if it
  names the schema, `TODO.md` (tick "allow track audio editing in the editor"; remove the Milestone 3 duplicates
  "Original audio of the videos" and the "Video audio" lane)

- [ ] **Step 1:** Edit the documents; every number in them matches the Global Constraints.
- [ ] **Step 2:** `rg -n 'audio\.ranges|schema 3|schema_version: 3' SPEC*.md UI-SPEC*.md README.md` — only historical
  mentions (migration) remain.
- [ ] **Step 3:** Run `scripts/test-docker.sh` — PASS.
- [ ] **Step 4: Propose commit:** `docs(spec): document the clip audio lane`.
