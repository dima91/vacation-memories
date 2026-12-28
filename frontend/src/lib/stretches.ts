// What the bar of a video shows: moments (what passed the analysis), at most one clip each, and the discarded parts.
// Derived from the catalog and the plan, never stored; the stretches are sorted and do not overlap.
import type { CatalogItem, CatalogVideo, Plan, PlanElement } from "../api/types";
import { freeStretches, momentAround } from "./drag";
import { elementFromCandidate, newMoment } from "./planEdit";

export const MIN_STRETCH_SECONDS = 0.1; // shorter pieces are not listed
const MIN_CLIP_SECONDS = 1; // the server refuses a shorter moment
const TOUCHING = 1e-3;

interface Span {
  start: number;
  end: number;
}

export interface Stretch extends Span {
  kind: "moment" | "discarded";
  clip: PlanElement | null; // the clip of the timeline inside a moment
  best: CatalogItem | null; // the segment that stands for it
}

/** The parts of a span that no hole covers. */
const without = (span: Span, holes: readonly Span[]): Span[] => freeStretches(holes, span.end)
  .map((free) => ({ start: Math.max(free.min, span.start), end: Math.min(free.max, span.end) }))
  .filter((part) => part.end > part.start);

const hasRange = <T extends { start?: number; end?: number }>(entry: T): entry is T & Span => entry.start !== undefined && entry.end !== undefined;

export function stretchesOf(video: CatalogVideo, plan: Plan): Stretch[] {
  const segments = video.moments.filter(hasRange);
  const clips = plan.elements.filter((element) => element.type === "video" && element.source === video.source).filter(hasRange);
  const deleted = plan.excluded.filter((entry) => entry.source === video.source)
    .map((entry) => (entry.start === null || entry.end === null ? { start: 0, end: Infinity } : { start: entry.start, end: entry.end }));

  /** Among the segments under a span: a kept one first, then the highest score. */
  const bestIn = (span: Span): CatalogItem | null => segments
    .filter((segment) => Math.min(segment.end, span.end) - Math.max(segment.start, span.start) > TOUCHING)
    .sort((a, b) => Number(b.discard === null) - Number(a.discard === null) || (b.score.final ?? -1) - (a.score.final ?? -1))[0] ?? null;

  const found: Stretch[] = [];
  const length = video.duration ?? Infinity; // a segment may end a frame past it, and the server refuses a clip that does
  const add = (kind: Stretch["kind"], start: number, to: number, clip: PlanElement | null): boolean => {
    const end = Math.min(to, length);
    if (end - start < MIN_STRETCH_SECONDS - 1e-6) return false;
    found.push({ kind, start, end, clip, best: bestIn({ start, end }) });
    return true;
  };

  const joined: Span[] = [];
  const kept = segments.filter((segment) => segment.discard === null).flatMap((segment) => without(segment, deleted));
  for (const span of [...kept, ...clips].sort((a, b) => a.start - b.start)) {
    const last = joined[joined.length - 1];
    if (last && span.start - last.end <= TOUCHING) last.end = Math.max(last.end, span.end);
    else joined.push({ start: span.start, end: span.end });
  }

  // A joined span with several clips is cut at the end of each clip but the last: one clip per moment.
  for (const span of joined) {
    const inside = clips.filter((clip) => clip.start >= span.start && clip.end <= span.end).sort((a, b) => a.end - b.end);
    let from = span.start;
    for (let index = 0; index < Math.max(1, inside.length); index += 1) {
      const to = index < inside.length - 1 ? inside[index]!.end : span.end;
      if (add("moment", from, to, inside[index] ?? null)) from = to;
    }
  }

  for (const segment of segments.filter((entry) => entry.discard !== null)) {
    for (const part of without(segment, [...deleted, ...clips])) add("discarded", part.start, part.end, null);
  }
  return found.sort((a, b) => a.start - b.start);
}

export const stretchAt = (stretches: readonly Stretch[], at: number): Stretch | undefined =>
  stretches.find((stretch) => stretch.start <= at && at < stretch.end);

/** What is before and after the clip of a moment. */
const freeParts = (stretch: Stretch): Span[] => without(stretch, stretch.clip && hasRange(stretch.clip) ? [stretch.clip] : []);

/** Where to put a clip when no point was chosen: on the best segment, in the free part holding `near` or in the longer one. */
export function bestPoint(stretch: Stretch, near: number | null): number {
  const parts = freeParts(stretch);
  const part = parts.find((free) => near !== null && free.start <= near && near <= free.end)
    ?? parts.sort((a, b) => (b.end - b.start) - (a.end - a.start))[0] ?? stretch;
  const start = Math.max(part.start, stretch.best?.start ?? part.start);
  const end = Math.min(part.end, stretch.best?.end ?? part.end);
  return end > start ? (start + end) / 2 : (part.start + part.end) / 2;
}

/** The clip that adding at a point gives, if it can be saved: a discarded part whole, else about six seconds around the point. */
export function clipRange(stretch: Stretch, at: number): Span | null {
  if (stretch.kind === "discarded") return stretch.end - stretch.start < MIN_CLIP_SECONDS - 1e-6 ? null : { start: stretch.start, end: stretch.end };
  const part = freeParts(stretch).find((free) => free.start <= at && at <= free.end);
  return part ? momentAround({ point: at, freeStart: part.start, freeEnd: part.end }) : null;
}

/** Where "add the moments" puts its clips: on the best segment of every moment that has no clip yet and has room for one. */
export const clipPicks = (stretches: readonly Stretch[]): { stretch: Stretch; at: number }[] => stretches
  .filter((stretch) => stretch.kind === "moment" && !stretch.clip)
  .map((stretch) => ({ stretch, at: bestPoint(stretch, null) }))
  .filter(({ stretch, at }) => clipRange(stretch, at) !== null);

/** The new elements of the plan for some stretches; one with no room for a clip is skipped. */
export function clipElements(plan: Plan, video: CatalogVideo, picks: readonly { stretch: Stretch; at: number }[]): PlanElement[] {
  const elements: PlanElement[] = [];
  for (const { stretch, at } of picks) {
    const range = clipRange(stretch, at);
    if (!range) continue;
    const taken = { ...plan, elements: [...plan.elements, ...elements] };
    // What the segment under the point says (score, description), with the id and the range of a new clip.
    const segment = video.moments.filter(hasRange).find((entry) => entry.start <= at && at < entry.end) ?? stretch.best;
    elements.push({ ...(segment && elementFromCandidate(segment, plan)), ...newMoment(taken, video.source, range) });
  }
  return elements;
}
