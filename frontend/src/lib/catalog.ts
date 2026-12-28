// What the Media panel shows from the catalog: photos grouped by interest score (section 11).
import type { Catalog, CatalogItem, CatalogVideo, CandidateStatus as CatalogStatus, Plan } from "../api/types";
import type { MessageKey } from "../i18n/it";
import { isExcluded } from "./planEdit";
import { stretchesOf, type Stretch } from "./stretches";

export type PhotoGroupId = "high" | "medium" | "low" | "discarded" | "hidden";

export const GROUP_THRESHOLDS: readonly { id: "high" | "medium" | "low"; min: number }[] = [
  { id: "high", min: 0.8 },
  { id: "medium", min: 0.6 },
  { id: "low", min: 0 },
];

export interface PhotoGroup {
  id: PhotoGroupId;
  items: CatalogItem[];
}

export function groupOf(item: CatalogItem): PhotoGroupId {
  if (item.status === "excluded") return "hidden";
  if (item.status === "discarded" || item.score.final === null) return "discarded";
  return GROUP_THRESHOLDS.find((group) => (item.score.final ?? 0) >= group.min)?.id ?? "low";
}

/**
 * A group of near-duplicates shows its representative (the best one) with the count; the others are reached from it.
 * A duplicate that is already in the timeline is still listed.
 */
export function isShownInGrid(item: CatalogItem): boolean {
  return item.group === null || item.group.representative === item.id || item.status === "selected";
}

export function groupPhotos(photos: readonly CatalogItem[]): PhotoGroup[] {
  const order: PhotoGroupId[] = ["high", "medium", "low", "discarded", "hidden"];
  const buckets = new Map<PhotoGroupId, CatalogItem[]>(order.map((id) => [id, []]));
  for (const photo of photos) {
    if (isShownInGrid(photo) || photo.status === "discarded" || photo.status === "excluded") buckets.get(groupOf(photo))?.push(photo);
  }
  for (const items of buckets.values()) items.sort((a, b) => (b.score.final ?? -1) - (a.score.final ?? -1));
  return order.map((id) => ({ id, items: buckets.get(id) ?? [] }));
}

export function similarTo(photo: CatalogItem, photos: readonly CatalogItem[]): CatalogItem[] {
  if (!photo.group) return [];
  const representative = photo.group.representative;
  return photos.filter((other) => other.id !== photo.id && other.group?.representative === representative);
}

export const isBelowThreshold = (item: CatalogItem, threshold: number): boolean =>
  item.score.final !== null && item.score.final < threshold;

const DISCARD_KEYS = {
  mostly_black: "discard.mostly_black",
  below_technical_threshold: "discard.below_technical_threshold",
} as const;

/** The catalog key of the text for a discard reason of the analysis (an unknown reason gets the generic text). */
export function discardKey(reason: string): MessageKey {
  return (DISCARD_KEYS as Record<string, MessageKey>)[reason] ?? "discard.unknown";
}

// --- the catalog as the plan has it ---

function statusIn(item: CatalogItem, plan: Plan): CatalogStatus {
  if (plan.elements.some((element) => element.id === item.id)) return "selected";
  if (isExcluded(plan.excluded, item.source, item.start, item.end)) return "excluded";
  return item.discard ? "discarded" : "available";
}

/** A video as the panels show it: the segments of the analysis, and what its bar draws from them and the plan. */
export interface VideoView extends CatalogVideo {
  stretches: Stretch[];
}

export interface CatalogView extends Omit<Catalog, "videos"> {
  videos: VideoView[];
}

/** The catalog with these videos (media ids) marked as without sound: the server found out when it read them. */
export function withoutSound<T extends Catalog>(catalog: T, silent: ReadonlySet<string>): T {
  if (silent.size === 0) return catalog;
  return { ...catalog, videos: catalog.videos.map((video) => (silent.has(video.media) ? { ...video, has_audio: false } : video)) };
}

/**
 * The statuses of the catalog and the stretches of the videos follow the plan on screen, not the one the server last
 * read: an element added, removed, trimmed or hidden shows at once.
 */
export function withPlan(catalog: Catalog, plan: Plan): CatalogView {
  const update = (item: CatalogItem): CatalogItem => {
    const status = statusIn(item, plan);
    return item.status === status ? item : { ...item, status };
  };
  return {
    ...catalog,
    photos: catalog.photos.map(update),
    videos: catalog.videos.map((video) => ({ ...video, moments: video.moments.map(update), stretches: stretchesOf(video, plan) })),
  };
}
