# Rendering the sound of the clips

Date: 2026-11-28. Status: draft, waiting for approval. Size: small change.

## Intent

The plan already says where the sound of the clips is worth hearing (`audio.ranges`, schema 3), but the rendered video
has only music or silence. After this step the full render and the full preview play the original sound in those
ranges, at the volume of each range, with the music lowered under it.

## Behavior

- `audio.ranges` are stretches of the **timeline**. In each one, every clip on screen is heard from the matching point
  of its source, according to the timeline of the clips that survived rendering.
- Sound follows the picture: across a dissolve the two clips crossfade; a `fade_in`, `fade_out` or `dip` of a clip
  fades its sound in the same way.
- Each range has a short fade at both edges (0.1 s), so it never starts or stops with a click.
- **Music ducking:** where clip sound is heard, the music gain goes down to `1 - (1 - 0.25) * min(volume, 1)`: 25% at
  volume 1 or more, unchanged at volume 0. The ramp lasts 0.5 s, ends where the sound starts and begins again where it
  stops. Where two ramps overlap, the lower gain wins.
- Photos and clips without an audio stream are silent and do not duck the music.
- With a clip track, the mix goes through a limiter, because a volume up to 1.5 plus music could clip.
- A hand-edited range that ends after the video is cut at the end, with a warning (`--render-only` does not run
  `plan_rules`).
- A source whose audio cannot be decoded is silent there, with a warning; the render goes on.
- Music muted or absent: the clip sound is still heard.
- `render_report.json` and the preview report gain a `clip_audio` block: number of ranges, seconds actually heard and
  the sources whose sound failed (`null` without ranges).

The three levels (0.25, 0.5 s, 0.1 s) are `RenderConfig` fields. They are initial values, to tune by ear on real videos.

## Approaches

| Approach | Trade-off |
| --- | --- |
| A. Audio inside the segments (as `SPEC.md` section 8 says) | Audio and picture share cuts and dissolves. It changes segments, their checks and block assembly, regenerates the whole segment cache, costs time even for plans without sound and needs uncompressed intermediate audio. |
| **B. Separate clip track (chosen)** | Segments, blocks and cache stay as they are. The position of the sound is computed apart from the picture, so tests must check the alignment. |

**Chosen by the user: B**, with ducking (not a plain sum, not muted music).

## How

- The renderer takes the final layout (after skipped clips and adjusted transitions and effects) and builds one
  temporary WAV as long as the video, only for the pieces that fall inside a range.
- Proposed, left to the builder to confirm: FFmpeg decodes each piece to float PCM, NumPy applies the envelopes and
  adds it at its position. This needs no huge filter graph and no batching.
- The last FFmpeg pass mixes that WAV with the ducked music.
- **A plan without ranges produces the same final FFmpeg command as today.**
- Timestamps of a source with an audio stream that starts late are respected when the piece is extracted.

## Checks

On synthetic clips with a different tone each, all in the containers:

- each tone is heard at its place and nowhere else (cuts, dissolve, block boundary, skipped clip);
- the music is quieter inside a range and back to its level outside;
- volume 0, volume 1.5, no music, a clip without audio, a photo inside a range, a range past the end;
- a plan without ranges gives the same command as before;
- the final file passes the existing FFprobe checks, and the whole test suite passes.

How it sounds on real vacation videos is not verified: that is the user's trial.

Documentation: `SPEC.md` sections 5b, 8 and 9, and the `[Unreleased]` section of `CHANGELOG.md`.

## Not in this step

- The "Video audio" lane and any editing of the ranges in the editor.
- Loudness normalization or level matching between clips.
- The per-clip previews of the editor.
- **Known problem, found by reading the code (not reproduced):** the editor keeps `audio.ranges` untouched while the
  clips are edited. After a reorder or removal, the sound is heard on whatever is now at that time. If the video gets
  shorter than the end of the last range, `plan_rules` refuses the save, and the editor has no control to fix it.
  Proposed as a separate fix, right after this step.
