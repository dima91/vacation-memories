# Editor

The editor is a local web server on top of the CLI: the analysis, the plan and the rendering stay the CLI, run as
child processes on the same files, so a project can be continued from either. The interface is in Italian, in React and
TypeScript (`frontend/`). It shows the analysis and the plan, and lets you edit the clips, their sound, the transitions
and the music, preview the result and export the video.

```sh
docker compose build editor           # after every change of the code
docker compose up -d editor nginx     # starts the editor and its proxy; Ollama is not needed
docker compose stop editor nginx
```

Then open `http://127.0.0.1:8080`. The port is published only on the `127.0.0.1` of the machine that runs Docker. On a
server without a display use an SSH tunnel and open the same address on your PC:

```sh
ssh -L 8080:127.0.0.1:8080 <server>
```

For a tunnel on another local port (`ssh -L 9090:127.0.0.1:8080 …`) add that address to `EDITOR_ALLOWED_HOSTS` in `.env`
(`127.0.0.1:9090,localhost:9090`): the editor refuses requests whose `Host` or `Origin` is not one of its own, so no
other web page open in your browser can use it.

## The flow

The first page lists the folders under `MEDIA_DIR` with the number of photos and videos and the state of
their project. A folder without a plan opens the settings (duration, structure, format, music, AI) and, with
"Analizza", the analysis with its progress and a stop button, then its report; if you asked for the AI and Ollama is not
available, the page offers to wait or to continue without it. A new project has the defaults of the CLI, except 1440p
instead of 1080p and hardware acceleration `auto`. A folder with a plan opens the editor: the Media panel (photos by interest score, videos with
their moments, transitions, music), the Detail panel (preview, scores, limits, the summary of the whole video) and the
timeline with zoom (also Ctrl and the mouse wheel), scrolling, the playhead, the transitions on the clips and the music. The settings stay reachable
from the top bar. The address holds the project (`#/p/<id>`), so a reload comes back to it.

## Editing the clips

Photos and moments go into the timeline by dragging them from the Media panel (or with "Aggiungi
alla timeline", "Aggiungi tutte" for a group and "Aggiungi i momenti" for a video); a clip is reordered by dragging it
(or with the "Sposta prima" and "Sposta dopo" buttons, or Alt and the arrows). A photo lasts 1 to 30 seconds: drag the
two handles of the selected photo, use the slider of the Detail panel or the arrow keys (0.1 s, Shift 1 s). "Nascondi la
foto" and "Elimina il momento" take an item out of the timeline and tell the planner not to choose it again;
"Ripristina" brings a photo back, a deleted moment only returns with Undo. Every limit comes from the server, which
checks the plan again on every save.

## Moments and clips

The bar of a video in the Videos tab shows its moments (dashed: what passed the analysis), the
clips in the timeline (solid, at most one in each moment) and the discarded parts (grey); on a long video it scrolls.
A click on a dashed part shows its preview, and "Aggiungi qui alla timeline" adds about six seconds around the point
clicked; dragging a moment, or "Aggiungi i momenti", adds about six seconds of its best part, and a grey part goes in
whole. A clip is trimmed from its two handles on the bar or from the sliders of the Detail panel, and a click on an
empty point of the bar adds a clip of about six seconds. "Rimuovi dalla timeline" takes out only the clip, "Elimina il
momento" the whole moment.

## Undo and saving

Undo and redo (the top bar, Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y) cover the last 60 changes; a drag or a
slider is one step. The plan is saved after every change, with the revision that was read: if it changed elsewhere (for
example by a command-line run) the editor offers to reload the version on disk or to overwrite it, keeping the
overwritten one in `plan_history/`. Delete removes the selected clip, Space plays and stops the preview, Escape clears
the selection. While another process uses the project, or the analysis runs, the plan is read-only.

## A new plan

"Rigenera il piano…" in the settings builds the plan again, after a confirmation. A copy of the
current plan always goes into `plan_history/` (the last 30), and the hidden photos and deleted moments are not chosen
again. A clip only taken out of the timeline can be chosen again: for what must not come back use "Nascondi la
foto" or "Elimina il momento".

## Problems of the analysis

When something failed that a new run may solve (a file that could not be read, an AI frame
that timed out or was left out of the time budget), the report button, at the end of the analysis and in the top bar,
shows a warning, and its tooltip says what and how many. The report explains each problem and what to do, and offers two
ways out. "Completa l'analisi" tries again only what is missing and leaves the plan as it is; "Rigenera il piano…"
does the same and then makes a new plan. The answers of the AI already obtained stay in the cache, and the frames that
failed before are tried last, so a few of them do not keep the others waiting. If the model does not answer in time,
first raise "Tempo massimo per fotogramma" in the advanced settings. A file that is really damaged keeps the warning on
until it is replaced or taken out of the folder.

## Editing the transitions

A transition of the library (Transizioni tab: "Da colore", "A colore",
"Passaggio per un colore") is dragged onto a clip of the timeline; without a drag, the buttons of a selected
clip put it at its start or end ("Da colore all'inizio", "A colore alla
fine", "Passaggio per un colore qui", the last one at the playhead), and "Applica a tutto il video" of a library
transition puts it wherever it makes sense ("from colour" on the first clip, "to colour" on
the last). A searchable list of FFmpeg's colours in the same tab sets the colour (black by default) of the transitions
added afterwards; the Detail panel of a transition changes its own colour, and a transition keeps its colour when it
moves. A transition moves by dragging, also onto another clip, snapping to the
nearest place it is allowed; it is resized with the two handles that appear when it is selected, the Detail sliders or
the arrow keys (0.1 s, Shift 1 s); Delete or "Rimuovi la transizione" remove it. A transition
never leaves its clip nor overlaps another effect of it, and lasts at least 0.2 s, so lengthening one never reaches the
clip next to it nor changes the length of the video; a clip has one fade in and one fade out, so a new one replaces
the one it finds there.

## Editing the music

Tracks of the music root (Musica tab) go onto the music lane by dragging them or with the "+"
button of their row; the tracks lie one after another, and are reordered by dragging their names on the lane or with the
"Brano prima" and "Brano dopo" buttons. "Taglia la musica qui" cuts the part under the playhead in two (each piece at
least a second); a part can be muted, has its own fade-in and fade-out, and "Elimina la parte" makes the following ones
shift (a track left without parts leaves the video; "Ripristina le parti eliminate" puts back what the tracks in the video
leave uncovered). The whole music is shifted against the video by dragging the body of a part, the arrow keys on it
(0.1 s, Shift 1 s) or the Detail slider, and "Riporta la musica all'inizio" brings it back; the part beyond the end of the
video is dimmed, and the export cuts it there with the final fade-out. Once the plan has a `music` block it replaces the
`--music` option and the music chosen in the settings, of which only the first track is used.

## Editing the sound of the clips

The "Audio video" lane, under the clips, shows the sound of every video clip: what
is heard is in color. A click on it selects the sound apart from the clip: the Detail panel has the volume (0 to 150%),
the fade-in, the fade-out and "Disattiva audio" ("Attiva audio" on a silent clip, which makes the whole clip heard); the
two handles on the lane, or the arrow keys on them (0.1 s, Shift 1 s), choose the stretch that is heard (at least
0.5 s). Delete turns the sound off. The sound belongs to its clip: it moves and leaves with it, a trim cuts it (and
turns it off, with a notice, when less than half a second is left), and two merged moments join theirs. The fades
of the video apply to the sound too. A video without an audio track says "Senza audio".

## Preview

The preview of the whole video is a job (`--render-only --preview`, short side 540 px, 24 fps) that starts by
itself after every new plan, unless "Prepara l'anteprima dopo ogni nuovo piano" is off in the settings; "Anteprima
completa" in the summary of the Detail panel starts it by hand. It plays in the summary; after any edit it is marked
"Anteprima non aggiornata" (top bar and summary) and "Aggiorna l'anteprima" makes it again. It is not real time, and a plan
saved while it renders leaves it marked as outdated. The preview of a single clip, in the Detail panel, plays the clip's
sound with its volume and fades (no music: hear the mix in the preview of the whole video) and follows the trim, the
duration and the sound (a moment after the last change) and has a retry button if FFmpeg could not make it. A moment of a
video bar, and a whole video of the Media panel, play in the same way (the first request for a long one waits for
FFmpeg), a moment from the point clicked; playing them does not move the playhead. A photo outside the timeline shows its
thumbnail.

## Export

"Esporta video" in the top bar asks for a file name (no extension: `memories` by default, the same as the
last export, with a warning if it would replace a file), then shows the progress with a stop button. When it ends the
dialog says where the file is (the path from `WORK_DIR`, for example `projects/<name>-<hash>/memories.mp4`) and offers it
for download; the summary lists every export with its path and a download link. The editor stays usable while it renders
(the render keeps the version of the plan it read when it started, and the page says so); only one job runs at a time, so
the button is off with the reason while another one runs, while edits are being saved or when there is no plan. A stopped
export starts again from where it was with the same name. If the final check fails (code 3) the message of the CLI is
shown and the `<name>.partial.mp4` file is offered for inspection; code 4 and the others show their message too.

## Projects

The editor lists the folders under `MEDIA_DIR`. Every folder has its own working folder,
`WORK_DIR/projects/<name>-<hash>/`, with the cache, the plan (`edit_plan.json`), `candidates.json` (the catalog the
analysis leaves for the editor), `project.json` (the settings), the logs and the videos. The CLI can work on the same
one: `docker compose run --rm -T app --input /media/<folder> --workdir /work/projects/<name>-<hash> …`.

## Jobs

Analysis and plan, preview and export are `python -m vacation_memories` processes started by the editor,
one at a time. Stopping the editor (`docker compose stop`) stops the job in an orderly way, and running it again
resumes it.

## Access

There is no authentication: on `127.0.0.1` any user of the machine can open the editor and so see the
photos. Use it on your own PC, or on a server whose users you trust.

## Without Ollama

The editor starts and works with Ollama stopped; it checks it only when you ask for an analysis
with AI, and then it never produces a result without AI silently.
