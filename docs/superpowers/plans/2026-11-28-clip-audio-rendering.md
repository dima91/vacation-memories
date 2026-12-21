# Clip Audio Rendering Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The full render and the full preview play the original sound of the clips inside `audio.ranges`, at each range's volume, with the music ducked under it.

**Architecture:** A new module `rendering/clip_audio.py` maps the ranges onto the final layout (pure NumPy: envelopes per clip, ducking curve), then decodes the needed pieces of the sources with FFmpeg and adds them into one raw float track on disk. The last FFmpeg pass multiplies the music by the ducking curve and mixes the clip track in. Segments, blocks and the segment cache do not change, and a plan without heard sound runs exactly today's final command.

**Tech Stack:** Python 3.12, NumPy 2.2.5 (already pinned), FFmpeg 5.1 (Debian bookworm), pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-clip-audio-rendering-design.md`

## Global Constraints

- All code and tests run in containers: `docker compose run --rm -T dev pytest ...`. Nothing on the host.
- Synthetic media only (`tests/render_fakes.py` generators, `./dev-media`). No real media.
- FFmpeg through `ToolRunner.ffmpeg` with an argument list, never `shell=True`.
- Temporary files under the render's `work` folder (`<workdir>/tmp/render-*`), removed at the end.
- No new dependency. Everything in English in the files.
- Claude does not commit: each task ends with a proposed commit message for the user (format `<type>(<scope>): <subject>`, max 50 chars).
- Levels, all `RenderConfig` fields: `clip_audio_duck_level: float = 0.25`, `clip_audio_duck_ramp_seconds: float = 0.5`, `clip_audio_edge_seconds: float = 0.1`, `clip_audio_limit: float = 0.95`.
- Music gain where clip sound is heard: `1 - (1 - duck_level) * min(volume, 1)`; overlapping ramps: the lower gain wins.
- A plan with no `audio` block, no ranges, or ranges where nothing is heard produces the same final FFmpeg command as today.

## Review Focus

1. A phone clip whose audio stream starts later than its video: the sound must stay in sync with the picture, not shift earlier (test in Task 2).
2. A mono 44.1 kHz source: resampled to stereo 48 kHz and heard on both channels (test in Task 2).
3. A clip skipped by the renderer (unreadable segment): the ranges follow the timeline of the surviving clips, as the picture does (test in Task 4).
4. A range across a dissolve that is also a block boundary (`block_size=2`): the two sounds crossfade where the pictures do (test in Task 4).
5. The preview (24 fps, smaller frames): the sound is at the same seconds as in the full render (test in Task 4).

---

### Task 1: Timeline mapping and ducking curve

Pure functions, no FFmpeg. They decide which piece of which source is heard where, with which gain.

**Files:**
- Create: `vacation_memories/rendering/clip_audio.py`
- Modify: `vacation_memories/rendering/render_config.py` (the four fields of Global Constraints)
- Test: `tests/test_clip_audio.py`

**Interfaces:**
- Consumes: `Layout`, `Placement` (`planning/transitions.py`), `ClipFade` (`rendering/render_filters.py`, kinds `FADE_IN`, `FADE_OUT`, `DIP` from `planning/edit_plan.py`), `AudioRange`, `PlanElement`, `VIDEO`.
- Produces:
  - `DUCK_RATE = 1000` (samples per second of the ducking curve)
  - `@dataclass(frozen=True) class Piece: clip: int; source: str; source_start: float; start: int; gain: np.ndarray; volume: float`. `clip` is the index in the layout, `source` relative to the input folder, `source_start` the seconds in the source of the first sample, `start` the timeline sample of the first sample, `gain` float32 of the piece's length (envelope × range gain × volume), `volume` the range's volume.
  - `plan_pieces(elements: list[PlanElement], layout: Layout, fades: list[tuple[ClipFade, ...]], ranges: tuple[AudioRange, ...], *, rate: int, edge: float) -> list[Piece]`
  - `ducking_gain(pieces: list[Piece], total: int, *, rate: int, level: float, ramp: float) -> np.ndarray` (float32, `ceil(total / rate * DUCK_RATE)` samples)
  - `clip_ranges(ranges, duration: float) -> tuple[tuple[AudioRange, ...], list[str]]`: ranges cut at `duration`, ranges starting after it dropped, and one warning per changed range.

- [ ] **Step 1: Write the failing tests** in `tests/test_clip_audio.py`, with a layout from `layout_timeline` at 10 fps and `rate=1000` so samples are easy to count:
  - `test_a_range_inside_one_clip_gives_one_piece_at_the_matching_source_time`: two 2 s clips, cut; the second is `video_element("b.mp4", 5, 7)`; range 2.5–3.5 → one piece, `clip == 1`, `source_start == 5.5`, `start == 2500`, `len(gain) == 1000`, `gain[500] == 1`.
  - `test_the_edges_of_a_range_fade_in_and_out`: same range, `edge=0.1` → `gain[0] == 0`, `gain[50] == approx(0.5, abs=0.01)`, `gain[100:900]` all 1, `gain[-1] == approx(0, abs=0.01)`.
  - `test_a_dissolve_crossfades_the_two_clips`: two 2 s clips with a 0.5 s dissolve (timeline 3.5 s), range 0–3.5, `edge=0` → two pieces; at timeline 1.75 s (middle of the dissolve) the outgoing gain and the incoming gain are both `approx(0.5, abs=0.02)` and add up to 1.
  - `test_clip_fades_and_dips_shape_the_sound`: one 3 s clip with `ClipFade(FADE_IN, 0, 10)` and `ClipFade(DIP, 15, 10)` → gain 0 at sample 0, 1 at 1.2 s, 0 at 2.0 s (the bottom of the dip), 1 at 2.6 s.
  - `test_photos_give_no_piece`: a photo under a range → `[]`.
  - `test_volume_scales_the_gain_and_zero_gives_no_piece`: volume 1.5 → `gain.max() == approx(1.5)`; volume 0 → no piece.
  - `test_a_range_across_two_clips_gives_one_piece_per_clip`: two 2 s clips, cut, range 1–3 → two pieces covering 1–2 and 2–3.
  - `test_ducking_ends_its_ramp_where_the_sound_starts`: one piece from 2 s to 3 s, volume 1, `level=0.25`, `ramp=0.5` → curve 1 at 1.4 s, `approx(0.625, abs=0.01)` at 1.75 s, 0.25 from 2.0 to 3.0 s, `approx(0.625, abs=0.01)` at 3.25 s, 1 at 3.6 s.
  - `test_ducking_follows_the_volume_and_the_lower_gain_wins`: volume 0.5 → 0.625 inside; two pieces 1 s apart with 0.5 s ramps → the curve between them never goes above the lower of the two ramps.
  - `test_ranges_past_the_end_are_cut_with_a_warning`: ranges (1, 4) and (5, 6), duration 3 → `((1, 3),)`, two warnings.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm -T dev pytest tests/test_clip_audio.py -v`
Expected: FAIL, `ModuleNotFoundError: vacation_memories.rendering.clip_audio`

- [ ] **Step 3: Implement the module.**
  - The envelope of clip `i` spans its placement `[start_frame, end_frame)`: a linear ramp 0→1 over its own `dissolve_frames` at the start, a linear ramp 1→0 over the next clip's `dissolve_frames` at the end (equal-gain, like `xfade=fade`), times its `ClipFade`s (a `DIP` goes down over `frames // 2` and up over the rest, as `fade_statements` does). Frames become samples with `round(frame * rate / fps)`.
  - The range gain over a clip's span: `volume` inside each range, with linear edges of `min(edge, length / 2)` inside the range, 0 outside.
  - One `Piece` per (clip, range) overlap, trimmed to the samples where the gain is above 0; skip pieces that are all zero.
  - `ducking_gain`: for each piece, a trapezoid at `DUCK_RATE` with depth `1 - (1 - level) * min(volume, 1)` over the piece's span, ramping down over the `ramp` seconds before it and up over the `ramp` seconds after; the curve is the element-wise minimum of all trapezoids and 1.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm -T dev pytest tests/test_clip_audio.py -v`
Expected: PASS

- [ ] **Step 5: Propose the commit** `feat(render): map clip sound onto the timeline`

---

### Task 2: Decoding the pieces into the clip track

**Files:**
- Modify: `vacation_memories/rendering/clip_audio.py`
- Modify: `tests/render_fakes.py` (helper `dominant_frequency`)
- Test: `tests/test_clip_audio.py`

**Interfaces:**
- Consumes: `Piece`, `ducking_gain` (Task 1); `probe` (`analysis/media_probe.py`, `Probe.audio` is `None` without an audio stream); `ToolRunner`, `ToolError`, `Interrupted`.
- Produces:
  - `@dataclass(frozen=True) class ClipTrack: track: Path; gain: Path; heard: list[Piece]; failed: list[str]` (`track`: raw `f32le` stereo at `rate`; `gain`: raw `f32le` mono at `DUCK_RATE`; `failed`: relative sources whose sound could not be read)
  - `build_clip_track(pieces: list[Piece], *, input_dir: Path, folder: Path, total: int, rate: int, config: RenderConfig, runner: ToolRunner, warn: Callable[[str], None]) -> ClipTrack | None` (`None` when no piece is heard)
  - `dominant_frequency(path: Path, start: float, length: float) -> float` in `tests/render_fakes.py`

- [ ] **Step 1: Write the failing tests** (real FFmpeg, sources from `sound_clip(..., audio="sine=frequency=N")`):
  - `test_the_track_holds_each_tone_at_its_place`: pieces of a 440 Hz and an 880 Hz clip at 0–1 s and 2–3 s of a 4 s timeline → reading `track` back with `np.fromfile` and an FFT: 440 at 0.5 s, 880 at 2.5 s, silence (peak < 1e-4) at 1.5 s and 3.5 s.
  - `test_a_source_without_audio_is_silent_and_left_out`: a `solid_clip` (no audio) → `None`, no warning (it is not a failure).
  - `test_an_unreadable_audio_stream_is_silent_with_a_warning`: a clip whose file is replaced with garbage after the pieces are planned → `failed == ["x.mp4"]`, one warning, the other pieces still in `track`.
  - `test_late_audio_stays_in_sync` (Review Focus 1): a clip whose audio starts 0.5 s after its video (`-itsoffset 0.5` on the audio input when generating it); piece at source 0–2 s → the first 0.5 s of the track are silent, the tone follows.
  - `test_mono_44k_source_is_stereo_48k` (Review Focus 2): a mono 44.1 kHz source → both channels carry the tone, and the track has `total * 2` samples.
  - `test_the_gain_file_is_the_ducking_curve`: `np.fromfile(gain)` equals `ducking_gain(heard, ...)`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm -T dev pytest tests/test_clip_audio.py -v`
Expected: the new tests FAIL with `ImportError` on `build_clip_track`

- [ ] **Step 3: Implement `build_clip_track` and `dominant_frequency`.**
  - Probe each source once (cache by path); no audio stream → drop its pieces silently.
  - Decode one piece: `["-ss", start, "-t", seconds, "-i", source, "-vn", "-sn", "-dn", "-af", f"aresample={rate}:async=1:first_pts=0", "-ac", "2", "-f", "f32le", "-"]`. Input seeking keeps the source's timestamps, so a late audio stream is padded at the front by `first_pts=0`. Pad or cut the result to the piece's length.
  - `ToolError` or a short/empty decode → add the source to `failed` and `warn(f"{source}: the sound of the clip could not be read, it stays silent")`, once per source. `Interrupted` propagates.
  - The track is an `np.memmap(folder / "clips.f32", dtype="<f4", mode="w+", shape=(total, 2))` (it stays on disk, not in RAM), each piece added as `samples * gain[:, None]`. The gain is `ducking_gain(heard, ...)` written with `tofile` to `folder / "duck.f32"`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm -T dev pytest tests/test_clip_audio.py -v`
Expected: PASS

- [ ] **Step 5: Propose the commit** `feat(render): build the sound track of the clips`

---

### Task 3: Mixing in the last FFmpeg pass

**Files:**
- Modify: `vacation_memories/rendering/render_filters.py` (new `clip_mix_statements`)
- Modify: `vacation_memories/rendering/assembly.py:66-130` (`render_final`, `_run`, `_audio`)
- Modify: `Dockerfile:42` and `vacation_memories/core/doctor.py` (filter lists: add `amultiply amix alimiter`)
- Test: `tests/test_render_filters.py`, `tests/test_doctor.py`

**Interfaces:**
- Consumes: `ClipTrack` (Task 2), `DUCK_RATE`, `RenderConfig.clip_audio_limit`.
- Produces:
  - `clip_mix_statements(*, music_label: str, track_input: int, gain_input: int, sample_rate: int, duration: float, limit: float, out_label: str = "aout") -> str`
  - `Assembler.render_final(inputs, items, target, encoder, music, fades, clips: ClipTrack | None = None) -> None`

- [ ] **Step 1: Write the failing tests**
  - `test_clip_mix_ducks_the_music_and_adds_the_clips` (string test): contains `amultiply`, `amix=inputs=2:normalize=0`, `alimiter=limit=0.95:level=disabled`, `pan=stereo|c0=c0|c1=c0` on the gain input, and ends with `atrim=duration=...` and `[aout]`.
  - `test_clip_mix_runs_on_ffmpeg`: run the graph with real FFmpeg on a 3 s 440 Hz music input, a clip track of 880 Hz from 1 to 2 s and a gain file 0.25 from 1 to 2 s → output is 3.0 s; the music level at 1.5 s is about 12 dB lower than at 0.5 s (`volume` of a band-passed copy, or `dominant_frequency` plus RMS of the 440 Hz bin); 880 Hz is there only between 1 and 2 s. This test fails if FFmpeg 5.1 lacks an option.
  - `test_render_final_without_clips_runs_the_same_command`: with a recording `ToolRunner` fake, `render_final(..., clips=None)` passes a `-filter_complex` equal to `block_graph(...) + ";" + audio_graph(...)` (today's graph) and has no `f32le` input.
  - In `tests/test_doctor.py`: a missing `amultiply` is reported like the other required filters.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm -T dev pytest tests/test_render_filters.py tests/test_doctor.py -v`
Expected: the new tests FAIL

- [ ] **Step 3: Implement.** When `clips` is given, `_audio` builds the music graph with `out_label="music"` (the existing `audio_graph` / `parts_audio_graph` already take `out_label`), appends the inputs `-f f32le -ar <rate> -ac 2 -i clips.f32` and `-f f32le -ar 1000 -ac 1 -i duck.f32`, and adds:

```
[G:a]aresample=<rate>,pan=stereo|c0=c0|c1=c0,apad,atrim=duration=<d>[duck];
[music][duck]amultiply[ducked];
[T:a]aformat=sample_fmts=fltp:channel_layouts=stereo[clips];
[ducked][clips]amix=inputs=2:normalize=0:duration=first,alimiter=limit=<limit>:level=disabled,
atrim=duration=<d>,asetpts=PTS-STARTPTS[aout]
```

No extra fade on the clip track here: the music graph keeps its own fades, and the video's final `fade_out` is already in the clip envelopes of Task 1 (the last clip's `ClipFade`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose run --rm -T dev pytest tests/test_render_filters.py tests/test_doctor.py tests/test_renderer.py -v`
Expected: PASS (the existing renderer tests show the default path is unchanged)

- [ ] **Step 5: Propose the commit** `feat(render): mix the clip sound with ducked music`

---

### Task 4: Renderer wiring, report and end-to-end tests

**Files:**
- Modify: `vacation_memories/rendering/renderer.py:256-330` (after `music_fades`; `_report`)
- Test: `tests/test_render_clip_audio.py` (new; reuses the `media` style fixture of `tests/test_renderer.py`)

**Interfaces:**
- Consumes: `clip_ranges`, `plan_pieces`, `build_clip_track` (Tasks 1–2), `render_final(..., clips=...)` (Task 3).
- Produces: report key `clip_audio`: `None` without ranges, otherwise `{"ranges": int, "heard_seconds": float, "failed": list[str]}` (`heard_seconds`: seconds of the timeline covered by at least one heard piece, rounded to 0.001).

- [ ] **Step 1: Write the failing tests** (real renders, 320×180 at 30 fps, `NO_FADES` config; each clip a `sound_clip` with its own color and tone):
  - `test_each_tone_is_heard_in_its_range_and_nowhere_else`: clips 440/660/880 Hz, 2 s each, cuts, range 2.2–3.8 → at 3.0 s the dominant frequency is 660, at 1.0 s and 5.0 s only the music (or silence).
  - `test_music_is_ducked_inside_a_range_and_back_outside`: music `music_file(..., frequency=220)`, range 2–4 → the 220 Hz level inside is about 12 dB lower than at 1 s and at 5 s.
  - `test_volume_zero_and_volume_one_and_a_half`: volume 0 → no clip tone, music not ducked, `heard_seconds == 0`; volume 1.5 → file passes every check (no clipping past the limiter: peak ≤ -0.3 dBFS).
  - `test_a_photo_or_a_silent_clip_in_a_range_is_silent_and_does_not_duck`.
  - `test_no_music_still_plays_the_clip_sound`.
  - `test_a_range_past_the_end_is_cut_with_a_warning`: hand-written range up to 10 s on a 6 s video → `result.ok`, warning in the report, `clip_audio.heard_seconds <= 6`.
  - `test_a_plan_without_ranges_runs_the_same_final_command` (recording runner, or check the report `clip_audio is None` and no `.f32` input in the last FFmpeg call).
  - `test_a_skipped_clip_moves_the_sound_with_the_picture` (Review Focus 3): the middle clip's source unreadable → the third clip's tone is heard where its color is.
  - `test_a_dissolve_across_blocks_crossfades_the_sound` (Review Focus 4): `block_size=2`, a 0.5 s dissolve between clip 2 and 3 → at the middle of the dissolve both tones are present.
  - `test_the_preview_has_the_sound_at_the_same_seconds` (Review Focus 5): `preview=True` → the same dominant frequencies at the same seconds as the full render.
  - Every test also asserts `result.ok` (the existing FFprobe checks on the final file pass).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm -T dev pytest tests/test_render_clip_audio.py -v`
Expected: FAIL (no clip sound in the output, no `clip_audio` key)

- [ ] **Step 3: Implement.** In `_render`, after the effects: `ranges, notes = clip_ranges(plan.audio.ranges, layout.duration)` (skip all of it when `plan.audio` is `None` or has no ranges), `warn` each note, `plan_pieces(elements, layout, effects.fades, ranges, rate=config.audio_sample_rate, edge=config.clip_audio_edge_seconds)`, then `build_clip_track(..., folder=work, total=round(layout.duration * rate))` and pass it to both `render_final` calls. Add `"clip_audio"` to `_report`. Add a phase `"preparing the sound of the clips"` to `progress` only when there are pieces.

- [ ] **Step 4: Run the whole suite**

Run: `docker compose run --rm -T dev pytest`
Expected: all pass; the skipped count is the same as before the change (3).

- [ ] **Step 5: Propose the commit** `feat(render): play the clip sound in its ranges`

---

### Task 5: Documentation and image check

**Files:**
- Modify: `SPEC.md` section 5b ("In the plan": the rendered video now keeps the sound; the lane is still Milestone 3), section 8 ("Audio": the segments stay silent; the clip sound is a separate track mixed in the last pass), section 9 (ducking and its levels)
- Modify: `CHANGELOG.md` `[Unreleased]`: the audio analysis and the `audio` block already on the branch, and this rendering
- Do not touch the Italian `*.it.md` files (the user's decision, as for U7)

- [ ] **Step 1: Write the documentation changes** above, in the style of the surrounding text.
- [ ] **Step 2: Rebuild and try the CLI on the synthetic media**

Run: `docker compose build app && docker compose run --rm -T app --duration 30 --output prova.mp4`
Expected: exit 0; the summary shows the sound ranges; `work/render_report.json` has a `clip_audio` block. (If `./dev-media` has no clip with interesting sound, the block is `null`: say so in the report, do not invent media.)

- [ ] **Step 3: Run `scripts/test-docker.sh`**

Expected: passes (the runtime image has the three new filters).

- [ ] **Step 4: Propose the commit** `docs(spec): document the clip sound in renders`
