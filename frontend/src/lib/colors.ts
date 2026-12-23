// The colours of FFmpeg's list (the catalog's `colors`) as the interface shows them. A transition's colour is one of
// their names or `#RRGGBB`; the name has no fixed case ("Navy", "navy").
import type { CSSProperties } from "react";
import type { FfmpegColor } from "../api/types";

/** The `#rrggbb` of a colour value: itself when it is a hex code, the list's entry for a name, black for one the list lacks. */
export function hexOf(colors: readonly FfmpegColor[], value: string): string {
  if (value.startsWith("#")) return value;
  return colors.find((color) => color.name.toLowerCase() === value.toLowerCase())?.hex ?? "#000000";
}

/** The colors whose name contains `query`, without case. */
export const matching = (colors: readonly FfmpegColor[], query: string): FfmpegColor[] =>
  colors.filter((color) => color.name.toLowerCase().includes(query.trim().toLowerCase()));

/** `--fx` is the colour a swatch or a block of the timeline fades through (`styles.css`). */
export const fxStyle = (hex: string): CSSProperties => ({ "--fx": hex } as CSSProperties);
