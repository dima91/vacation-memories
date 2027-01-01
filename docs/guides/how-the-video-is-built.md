# How the video is built

1. **Analysis.** Every photo, and every scene of a clip in parts of at most 10 s, gets a technical score (sharpness,
   exposure, contrast, black frames): below the threshold it is discarded, and of a group of near-duplicates only
   the best is kept. With the AI, the vision model gives each analyzed photo or part a moment type (`scenery`, `social`,
   `action`, `detail`, `transition`, `other`) and a value from 1 to 5. The final score weighs the narrative side
   (AI value, uniqueness, variety, motion, spread over time, sound) more than the technical one. Without the AI there
   are no moment types, and the narrative side uses only uniqueness, motion, spread over time and sound. The sound of
   the clips is classified by a small local model in the image, with or without the AI: speech, laughter, applause or
   live music raise the score, and a part with interesting sound is kept even below the technical threshold.
2. **Time order.** The capture time comes from EXIF `DateTimeOriginal` (then `DateTimeDigitized`, `DateTime`) for
   photos, and from `com.apple.quicktime.creationdate` or `creation_time`, the start of the recording, for clips. A
   part of a clip takes the start of the recording plus its position in the file. A file without a date in its
   metadata takes the date of the file, in the `ASSUME_TZ` time zone. Embedded dates are used as written, as the
   local time of the camera: a `Z` suffix is ignored, because some action cameras write their local time with it.
   The exception are the clips of Android devices (recognized by the `com.android.version` tag), whose
   `creation_time` really is UTC: they are converted with the UTC offset written in the photo nearest in time, or
   with `ASSUME_TZ` if no photo has one; with neither, they stay as written. A clip that lost that tag (e.g. through
   a messaging app or a video editor) is not converted.
3. **Structure** (`--structure narrative`, the default). Five sections, as shares of `--duration` that can move
   within a range to fit the material:
   - Opening (10%): the best moments of the whole vacation, as quick clips of at most 3 s, one per clip, in time
     order;
   - Beginning (20%), Development (45%) and Finale (20%): the rest of the material, split into three consecutive
     stretches of time in proportion to the material, not to the calendar days. Each stretch is filled in score
     order and shown in time order;
   - Closing (5%): a calm, technically good shot, preferably from the end of the vacation. It is chosen by these
     criteria, so it may come from an earlier moment.

   Time therefore goes back at the start of the Beginning, because the Opening is a teaser of the whole vacation,
   and sometimes at the Closing. Targets under 60 s, or fewer than 15 usable clips, use a compressed structure: an
   Opening of at most 5 s, one chronological body and a Closing of one clip. The plan reports it in a warning, with the cause. `--structure chronological` drops the
   sections: one selection in time order. `--structure chronological-bookends` ("Cronologica con intro e chiusura"
   in the editor) keeps the Opening and the Closing, with one chronological body instead of the three stretches
   (85% of the duration), so nothing reserves time for each stretch of the vacation.
4. **Variety.** At most 3 clips of the same moment type in a row; no file over 20% of the duration (at least 10 s);
   `transition` clips only between two days and at most 10% of the time. A section that runs out of material gives
   its time to the others, never by repeating clips.
5. **Durations.** Photos 3-4 s, clips 3-8 s (`scenery` 0.5 s longer, `detail` at most 3 s); under 60 s, photos
   2-3 s and clips 2-4 s. The durations are adjusted so that the video lasts what was asked; if the material is not
   enough, the video is shorter and the report says why.

A clip with several good moments is not cut into many short pieces: it gives one piece to each section, the Opening
included. The clip of the Closing gives none to the section before it, where it would end one section and start
again in the next. A further good moment of a clip already in the section lengthens that shot, without a break,
into the next part of the same clip, up to 15 s (`video_shot_max_seconds`); in the Opening, and once the shot is
full, the other moments are left out. A second piece of the same clip comes only when the section would otherwise
run short, and the report says so. In the Closing this gives one calm, continuous shot. Such a shot says
"continuous shot over N adjacent segments" in its reason, and `runtime.extended_shots` counts them. Targets under
60 s and the `detail` and `transition` clips keep their ordinary durations.

## Known limits

- Duplicates are recognized by a perceptual hash: the same scene with another framing, zoom or moment, or a photo
  and a frame of a clip of the same scene, are not grouped.
- Days come from the dates written in the files (see "Time order" above). A file without one takes its file
  date, so a copy that resets the file dates puts it on the wrong day. Places are not known: a new day, not a new
  place, opens with a landscape.
- The order follows the clock of each camera. Two cameras whose clocks differ (or one set to another time zone)
  interleave their shots wrongly, and a file with a wrong date ends up far from its moment: remove it from the
  media folder, or fix its date in a copy.
- Small vision models may confuse `detail`, `transition` and `scenery`; the analysis covers only as many frames as
  the AI budget allows, and the others are ranked without it.
- When the AI labels almost everything with the same moment type, the rule "at most 3 clips of the same type in a
  row" gives way rather than the duration, and the report says so.
- A continuous shot grows only into parts of the clip that passed the technical threshold and were not grouped as
  near-duplicates: an almost still scene, whose parts look alike, keeps ordinary clips.
- The scores and shares are initial values, tuned on synthetic media only.
- Rendering above 1080p with the software encoder is much slower; use `--preview` for trials.
