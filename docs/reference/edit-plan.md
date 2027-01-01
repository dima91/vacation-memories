# The edit plan

`WORK_DIR/edit_plan.json` lists every clip with its section, scores (`technical_score`, `narrative_score` and the
final score), moment type, capture date and the reason it was chosen. Its `runtime` key says how the sections were
filled, whether a budget was redistributed, how much the AI covered, and why the video is shorter when the material
is not enough.

The plan is `schema_version: 5`. Every clip has a stable `id`, an `origin` (`planner`, or `user` for a clip added by
hand) and its `effects` (`fade_in`, `fade_out`, `dip`, each with `offset` and `duration`): every effect lives inside its
clip, so the clips never overlap and the video lasts the sum of its clips. The fade from black and to black are effects
of the first and last clip, and a change between two clips that is not a cut is the `fade_out` of the first plus the
`fade_in` of the second. An effect may carry a `color` (an FFmpeg colour name such as `white` or `navy`, or
`#RRGGBB`) to fade through instead of black; it is left out of the plan when it is black. At
plan level `excluded` lists the moments deleted by hand, which the planner never chooses again, and `music` the
tracks, their parts and the shift of the music. A schema 1 plan is still read and rendered as before (its
`transition_in` becomes a pair of fades), and so are schema 2 to 4 plans; they are written as schema 5 the next time
they are saved. A cross-dissolve of `d` seconds in an older plan becomes a `fade_out` and a `fade_in` of `d/2` each, and
since the clips no longer overlap the video gets longer by the length of its dissolves (a warning says so). Versions of
the program before schema 5 do not read it.

A video clip may have `audio`, the stretch of its own sound that is heard: `start` and `end` (seconds of its video,
inside the clip), `volume` (0 to 1.5), `fade_in`, `fade_out` and `origin`. A clip without it is silent. The planner
writes it where the sound is interesting; the render plays it, faded as the picture is, and lowers the
music under it.

The renderer applies the effects of every clip: `fade_in` and `fade_out` at the edges of the clip (also in the middle
of the video), a `dip` (to its colour and back) anywhere, black unless the effect has a `color`. The fade from black and to black of
the video are no longer global: they are the effects of the first and last clip. An effect that leaves its clip,
overlaps another effect, or lasts less than 0.2 s is reduced or left out, with a warning, and
`render_report.json` lists what was applied and what was changed (`effects`).

The `music` block of the plan lists the tracks (files relative to the music folder, `music_dir`), in order, each cut
into parts (`start` and `end` in seconds of the track, `muted`, `fade_in`, `fade_out`), and an `offset`: positive, the
music starts later; negative, it skips its beginning. The music beyond the end of the video is cut, with a fade out as
long as the last `fade_out` effect of the video (3 s without one), and a music that is shorter leaves the rest silent.
A plan without a `music` block plays the `--music` file as before.
