"""The colour names of `ffmpeg -colors`, read for the editor's catalog."""

import logging

from vacation_memories.core.process import ToolError, ToolResult
from vacation_memories.rendering.colors import FALLBACK_COLORS, ffmpeg_colors

OUTPUT = """name                             #RRGGBB
AliceBlue                        #f0f8ff
AntiqueWhite                     #FAEBD7
Black                            #000000
  
not a colour line
"""


class FakeRunner:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    def ffmpeg(self, args):
        self.calls.append(args)
        if self.error:
            raise self.error
        return self.result


def test_the_colours_are_read_in_ffmpegs_order_without_the_header():
    runner = FakeRunner(ToolResult(0, OUTPUT.encode(), ""))
    assert ffmpeg_colors(runner) == [
        {"name": "AliceBlue", "hex": "#f0f8ff"},
        {"name": "AntiqueWhite", "hex": "#faebd7"},
        {"name": "Black", "hex": "#000000"},
    ]
    assert runner.calls == [["-colors"]]


def test_black_and_white_are_offered_when_ffmpeg_fails(caplog):
    runner = FakeRunner(error=ToolError(["ffmpeg"], 1, "boom"))
    with caplog.at_level(logging.WARNING):
        assert ffmpeg_colors(runner) == FALLBACK_COLORS
    assert "could not list the FFmpeg colours" in caplog.text


def test_black_and_white_are_offered_when_ffmpeg_prints_no_colour(caplog):
    with caplog.at_level(logging.WARNING):
        assert ffmpeg_colors(FakeRunner(ToolResult(0, b"", ""))) == FALLBACK_COLORS
    assert "printed no colour" in caplog.text
