// The user's edits of the sound of a clip (section 12 of UI-SPEC.md), as pure functions like those of `planEdit.ts`.
// A clip carries its sound (`audio`, in seconds of its video), so moving or removing it needs nothing here. No edit of
// the sound moves a clip, so the destination times stay as they are.
import type { ClipAudio, Plan, PlanElement, PlanLimits } from "../api/types";
import { STEP, snap } from "./drag";
import { clamp } from "./timeline";

export type SoundLimits = PlanLimits["audio"];

const EDGE_SECONDS = 0.05; // under a frame at 24 fps: a stretch this close to the edge of its clip reaches it
const TOLERANCE = 1e-6;

const round6 = (value: number): number => Math.round(value * 1e6) / 1e6;

/** The fades kept inside a stretch of `length` seconds: the fade-in first, the fade-out in what is left. */
function fitFades(audio: ClipAudio): ClipAudio {
  const length = round6(audio.end - audio.start);
  const fadeIn = Math.min(audio.fade_in, length);
  const fadeOut = Math.min(audio.fade_out, round6(length - fadeIn));
  return fadeIn === audio.fade_in && fadeOut === audio.fade_out ? audio : { ...audio, fade_in: fadeIn, fade_out: fadeOut };
}

const same = (a: ClipAudio, b: ClipAudio): boolean =>
  (["start", "end", "volume", "fade_in", "fade_out"] as const).every((key) => Math.abs(a[key] - b[key]) < TOLERANCE);

export function silenced(element: PlanElement): PlanElement {
  if (!element.audio) return element;
  const { audio: _gone, ...rest } = element;
  return rest;
}

function withElement(plan: Plan, id: string, change: (element: PlanElement) => PlanElement): Plan {
  const elements = plan.elements.map((element) => (element.id === id ? change(element) : element));
  return elements.every((element, index) => element === plan.elements[index]) ? plan : { ...plan, elements };
}

/** A change of the sound the clip has; it becomes the user's. A change that changes nothing leaves the plan as it is. */
function withSound(plan: Plan, id: string, change: (audio: ClipAudio, element: PlanElement) => ClipAudio): Plan {
  return withElement(plan, id, (element) => {
    if (!element.audio) return element;
    const audio = change(element.audio, element);
    return same(audio, element.audio) ? element : { ...element, audio: { ...audio, origin: "user" } };
  });
}

/** The whole clip heard at volume 1; a clip already heard, or a photo, is left as it is. */
export function enableSound(plan: Plan, id: string): Plan {
  return withElement(plan, id, (element) => {
    if (element.type !== "video" || element.audio || element.start === undefined || element.end === undefined) return element;
    return { ...element, audio: { start: element.start, end: element.end, volume: 1, fade_in: 0, fade_out: 0, origin: "user" } };
  });
}

export const disableSound = (plan: Plan, id: string): Plan => withElement(plan, id, silenced);

/** One edge of the heard stretch moved: inside the clip, at least the minimum long. */
export function setSoundEdge(plan: Plan, id: string, edge: "start" | "end", value: number, limits: SoundLimits): Plan {
  return withSound(plan, id, (audio, element) => {
    const start = edge === "start" ? round6(clamp(snap(value), element.start ?? 0, audio.end - limits.min_length)) : audio.start;
    const end = edge === "end" ? round6(clamp(snap(value), audio.start + limits.min_length, element.end ?? audio.end)) : audio.end;
    return fitFades({ ...audio, start, end });
  });
}

export function setSoundVolume(plan: Plan, id: string, volume: number, limits: SoundLimits): Plan {
  return withSound(plan, id, (audio) => ({ ...audio, volume: clamp(snap(volume, limits.step), 0, limits.max_volume) }));
}

export function setSoundFade(plan: Plan, id: string, which: "in" | "out", seconds: number): Plan {
  return withSound(plan, id, (audio) => {
    const other = which === "in" ? audio.fade_out : audio.fade_in;
    const fade = round6(clamp(snap(seconds, STEP), 0, Math.max(0, audio.end - audio.start - other)));
    return which === "in" ? { ...audio, fade_in: fade } : { ...audio, fade_out: fade };
  });
}

/**
 * The sound of a clip whose extent went from `before`'s to `after`'s: the stretch stays on its seconds of the video and
 * is cut to the new extent; an edge that was at the edge of the clip follows it. What is left under `minLength` is dropped.
 */
export function fitSound(before: PlanElement, after: PlanElement, minLength: number): PlanElement {
  const audio = after.audio;
  if (!audio || after.start === undefined || after.end === undefined) return after;
  const start = audio.start - (before.start ?? 0) <= EDGE_SECONDS ? after.start : Math.max(audio.start, after.start);
  const end = (before.end ?? 0) - audio.end <= EDGE_SECONDS ? after.end : Math.min(audio.end, after.end);
  if (end - start < minLength - TOLERANCE) return silenced(after);
  const fitted = fitFades({ ...audio, start: round6(start), end: round6(end) });
  return same(fitted, audio) ? after : { ...after, audio: fitted };
}

/** How many clips that stay in the plan had sound and have none after an edit. */
export function lostSound(before: Plan, after: Plan): number {
  const silent = new Set(after.elements.filter((element) => !element.audio).map((element) => element.id));
  return before.elements.filter((element) => element.audio && silent.has(element.id)).length;
}
