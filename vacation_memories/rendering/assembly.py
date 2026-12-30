"""Phase B of rendering: segments joined with cuts, with the clips' fades, then the music.

A preview joins pieces that already have their fades (`Assembler.join`): the video is copied, only the
sound is encoded.

Long timelines are assembled in blocks of limited size (one filter graph with hundreds of inputs
would exhaust memory): every block is encoded on its own, then the blocks are joined and the audio
is added in one last pass. A timeline that fits in one block is assembled and finished in a
single pass (see `transitions.split_blocks`). The fades of a clip are made where its segment is joined,
so they are in the block files and the last pass only joins them.
"""

import os
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from vacation_memories.core.process import ToolRunner
from vacation_memories.rendering.clip_audio import DUCK_RATE, ClipTrack
from vacation_memories.rendering.encoders import Encoder, fps_mode_args, software_encoder, thread_args
from vacation_memories.rendering.music import LoopedTrack, PartsMusic
from vacation_memories.rendering.render_config import RenderConfig
from vacation_memories.rendering.render_filters import (
    BlockItem,
    MixPart,
    audio_graph,
    block_graph,
    clip_mix_statements,
    fps_text,
    parts_audio_graph,
)


@dataclass(frozen=True)
class MusicFades:
    """Seconds of the fade in and fade out of the music of a `--music` track, and of the plan's final fade out."""

    fade_in: float
    fade_out: float


def _music_inputs(music: LoopedTrack | PartsMusic | None) -> int:
    """How many FFmpeg inputs the music takes."""
    if isinstance(music, PartsMusic):
        return len(music.parts)
    return 0 if music is None else music.repeats


class Assembler:
    def __init__(
        self,
        *,
        runner: ToolRunner,
        config: RenderConfig,
        fps: Fraction,
        ffmpeg_version: str | None,
        threads: int | None,
        preview: bool = False,
    ):
        self.runner = runner
        self.config = config
        self.fps = fps
        self.ffmpeg_version = ffmpeg_version
        self.threads = threads
        self.aac_coder = config.preview_aac_coder if preview else None

    def render_block(self, inputs: list[Path], items: list[BlockItem], target: Path, preview: bool) -> None:
        """Join some segments into an intermediate file, encoded like the segments."""
        preset, crf = (
            (self.config.preview_preset, self.config.preview_crf)
            if preview
            else (self.config.segment_preset, self.config.segment_crf)
        )
        total = sum(item.frames for item in items)
        self._run(
            inputs, items, target, software_encoder(preset, crf), total, music=None, fades=None, audio=False, final=False
        )

    def render_final(
        self,
        inputs: list[Path],
        items: list[BlockItem],
        target: Path,
        encoder: Encoder,
        music: LoopedTrack | PartsMusic | None,
        fades: MusicFades,
        clips: ClipTrack | None = None,
    ) -> None:
        """Join the inputs, add the music (or silence) and the sound of the clips, and write the file."""
        total = sum(item.frames for item in items)
        self._run(
            inputs, items, target, encoder, total, music=music, fades=fades, audio=True, final=True, clips=clips,
        )

    def join(
        self, pieces: list[Path], frames: int, target: Path, music: LoopedTrack | PartsMusic | None, fades: MusicFades,
        clips: ClipTrack | None = None, *, folder: Path,
    ) -> None:
        """Copy the video of the pieces one after the other, without encoding it again, and add the sound.

        The pieces must share encoder settings and already have their fades. `folder` takes the list file.
        """
        listing = folder / "pieces.txt"
        listing.write_bytes(
            b"".join(b"file '" + os.fsencode(piece).replace(b"'", b"'\\''") + b"'\n" for piece in pieces)
        )
        arguments = ["-f", "concat", "-safe", "0", "-i", str(listing)]
        _, filtering, encode = thread_args(self.threads)
        graph = self._audio(arguments, 1, music, fades, float(frames / self.fps), clips)
        arguments += [*filtering, "-filter_complex", graph, "-map", "0:v", "-map", "[aout]"]
        arguments += ["-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn"]
        arguments += ["-c:v", "copy", "-video_track_timescale", str(self.config.video_timescale)]
        # The join offsets each piece by its container's duration, rounded to the millisecond: put every frame back
        # on the grid. shortcut: assumes no B-frames (the preview preset has none; the checks would catch them).
        arguments += ["-bsf:v", f"setts=ts=N/({fps_text(self.fps)}*TB)"]
        arguments += [*self._audio_codec_args(), "-movflags", "+faststart", *encode, str(target)]
        self.runner.ffmpeg(arguments)

    def _audio_codec_args(self) -> list[str]:
        coder = ["-aac_coder", self.aac_coder] if self.aac_coder else []
        rate = str(self.config.audio_sample_rate)
        return ["-c:a", "aac", *coder, "-b:a", self.config.audio_bitrate, "-ar", rate, "-ac", "2"]

    def _run(
        self, inputs, items, target: Path, encoder: Encoder, total: int, *, music, fades: MusicFades | None,
        audio: bool, final: bool, clips: ClipTrack | None = None,
    ) -> None:
        duration = float(total / self.fps)
        graph = block_graph(items, self.fps, output_filters=encoder.filter_suffix)

        decode, filtering, encode = thread_args(self.threads)
        arguments = list(encoder.input_args)
        for path in inputs:
            arguments += [*decode, "-i", str(path)]
        maps = ["-map", "[vout]"]
        if audio:
            graph += ";" + self._audio(arguments, len(inputs), music, fades, duration, clips)
            maps += ["-map", "[aout]"]

        arguments += [*filtering, "-filter_complex", graph, *maps, "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn"]
        arguments += ["-frames:v", str(total), *encoder.codec_args, *fps_mode_args(self.ffmpeg_version)]
        arguments += ["-r", fps_text(self.fps), "-video_track_timescale", str(self.config.video_timescale)]
        if audio:
            arguments += self._audio_codec_args()
        if final:
            arguments += ["-movflags", "+faststart"]
        arguments += [*encode, str(target)]
        self.runner.ffmpeg(arguments)

    def _audio(
        self, arguments: list[str], first: int, music, fades: MusicFades, duration: float, clips: ClipTrack | None,
    ) -> str:
        """The audio graph, and its files as FFmpeg inputs (appended to `arguments`, from input `first`)."""
        if clips is None:
            return self._music(arguments, first, music, fades, duration, "aout")
        rate = self.config.audio_sample_rate
        graph = self._music(arguments, first, music, fades, duration, "music")
        track_input = first + _music_inputs(music)
        arguments += ["-f", "f32le", "-ar", str(rate), "-ac", "2", "-i", str(clips.track)]
        arguments += ["-f", "f32le", "-ar", str(DUCK_RATE), "-ac", "1", "-i", str(clips.gain)]
        mix = clip_mix_statements(
            music_label="music", track_input=track_input, gain_input=track_input + 1, sample_rate=rate,
            duration=duration, limit=self.config.clip_audio_limit,
        )
        return f"{graph};{mix}"

    def _music(self, arguments: list[str], first: int, music, fades: MusicFades, duration: float, label: str) -> str:
        """The graph of the music (or silence) into `label`."""
        rate = self.config.audio_sample_rate
        if isinstance(music, PartsMusic):
            parts = []
            for number, part in enumerate(music.parts):
                arguments += ["-i", str(part.path)]
                parts.append(MixPart(first + number, part.start, part.end, part.muted, part.fade_in, part.fade_out))
            return parts_audio_graph(parts, offset=music.offset, duration=duration, sample_rate=rate,
                                     fade_out=fades.fade_out, out_label=label)
        music_inputs: list[int] = []
        if music is not None:
            music_inputs = list(range(first, first + music.repeats))
            for _ in music_inputs:
                arguments += ["-i", str(music.path)]
        return audio_graph(
            duration=duration,
            sample_rate=rate,
            fade_in=fades.fade_in,
            fade_out=fades.fade_out,
            music_inputs=music_inputs,
            crossfade=music.crossfade if music else 0.0,
            out_label=label,
        )
