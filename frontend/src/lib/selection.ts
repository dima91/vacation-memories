// What is selected in the editor: it decides what the Detail panel shows. Selection is not part of the plan.
import type { EffectType } from "../api/types";

export type Selection =
  | { kind: "timeline" }
  | { kind: "element"; id: string } // a clip of the plan (a photo or a moment of a video)
  | { kind: "candidate"; id: string } // a photo of the catalog, reached from the Media panel or from a duplicate
  | { kind: "moment"; media: string; at: number } // a point of a moment or of a discarded part of a video, in seconds
  | { kind: "video"; media: string }
  | { kind: "library"; type: EffectType } // a transition of the library
  | { kind: "effect"; element: string; id: string }
  | { kind: "sound"; element: string } // the sound of a clip of the plan, edited apart from its picture
  | { kind: "track"; file: string }
  | { kind: "part"; track: number; part: number };

export const NO_SELECTION: Selection = { kind: "timeline" };

export function sameSelection(a: Selection, b: Selection): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
