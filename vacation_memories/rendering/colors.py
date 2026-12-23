"""The colour names FFmpeg knows (`ffmpeg -colors`), which a fade may go to or come from."""

import logging
import re

from vacation_memories.core.process import ToolError, ToolRunner

logger = logging.getLogger(__name__)

_LINE = re.compile(r"(\w+)\s+(#[0-9a-fA-F]{6})")
FALLBACK_COLORS = [{"name": "Black", "hex": "#000000"}, {"name": "White", "hex": "#ffffff"}]


def ffmpeg_colors(runner: ToolRunner) -> list[dict]:
    """`[{name, hex}]` in FFmpeg's order; black and white if FFmpeg cannot say (a warning is logged)."""
    try:
        output = runner.ffmpeg(["-colors"]).stdout.decode("utf-8", errors="replace")
    except (ToolError, OSError) as error:
        logger.warning("could not list the FFmpeg colours, offering black and white only: %s", error)
        return list(FALLBACK_COLORS)
    colors = [{"name": found[1], "hex": found[2].lower()}
              for line in output.splitlines() if (found := _LINE.fullmatch(line.strip()))]
    if not colors:
        logger.warning("ffmpeg -colors printed no colour, offering black and white only")
        return list(FALLBACK_COLORS)
    return colors
