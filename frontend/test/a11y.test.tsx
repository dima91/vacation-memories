// Static accessibility checks without a real browser (section 15 of UI-SPEC.md): the components are rendered with
// `react-dom/server` on fixture data and every control must have a name, every reference an existing target.
import assert from "node:assert/strict";
import { createRef, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { test } from "node:test";
import { DetailPanel, type DetailProps } from "../src/components/DetailPanel";
import { MediaPanel, type MediaTab } from "../src/components/MediaPanel";
import { Timeline } from "../src/components/Timeline";
import { TopBar, type EditBar } from "../src/components/TopBar";
import { ExportDialog } from "../src/components/ExportDialog";
import { ExitButton, ExitDialog } from "../src/components/ExitButton";
import { Toast } from "../src/components/ui";
import { FolderList } from "../src/screens/FoldersScreen";
import { RegenerateDialog, SettingsForm, SettingsScreen } from "../src/screens/SettingsScreen";
import { Workspace } from "../src/screens/EditorScreen";
import { ProgressScreen, ReportButton } from "../src/screens/ProgressScreen";
import { ReportView, RetryAnalysis } from "../src/screens/ReportScreen";
import type { JobInfo, ProjectState, StatusResponse } from "../src/api/types";
import { withPlan } from "../src/lib/catalog";
import { clock } from "../src/lib/format";
import { NO_SELECTION, type Selection } from "../src/lib/selection";
import { editable, readOnly, rendering } from "./actions";
import { accessibleName, all, parseHtml, type HtmlNode } from "./dom";
import { aiAvailable, catalog, clone, folders, planDocument, projectNew, projectPlanned, projectRendered, report, waveform } from "./fixtures";

const waveforms = new Map([["brano.wav", waveform]]);
const sounds = new Map(catalog.videos.map((video) => [video.media, waveform] as const));
const noop = () => undefined;
/** The catalog as the Media panel gets it. */
const shown = withPlan(catalog, planDocument.plan);

const NEEDS_NAME = ["button", "input", "select", "textarea", "video", "summary"];
const ROLES_WITH_NAME = ["slider", "tab", "tablist", "progressbar", "separator", "tabpanel", "alertdialog"];

export function auditHtml(html: string, where: string): HtmlNode {
  const root = parseHtml(html);
  const problems: string[] = [];
  const ids = new Map<string, number>();
  all(root, (node) => "id" in node.attrs).forEach((node) => ids.set(node.attrs.id ?? "", (ids.get(node.attrs.id ?? "") ?? 0) + 1));
  for (const [id, count] of ids) if (count > 1) problems.push(`duplicate id ${id}`);

  for (const node of all(root, () => true)) {
    const label = `<${node.tag}${node.attrs.id ? `#${node.attrs.id}` : ""} ${node.attrs.class ?? ""}>`;
    const isHidden = node.attrs.type === "hidden";
    if ((NEEDS_NAME.includes(node.tag) || ROLES_WITH_NAME.includes(node.attrs.role ?? "")) && !isHidden && !accessibleName(node, root)) {
      problems.push(`${label} has no accessible name`);
    }
    if (node.tag === "img" && !("alt" in node.attrs)) problems.push(`${label} has no alt`);
    if (node.tag === "svg" && node.attrs["aria-hidden"] !== "true") problems.push(`${label} is not hidden from assistive technology`);
    for (const attribute of ["aria-labelledby", "aria-describedby", "aria-controls"]) {
      for (const id of (node.attrs[attribute] ?? "").split(/\s+/).filter(Boolean)) if (!ids.has(id)) problems.push(`${label} ${attribute} points to a missing #${id}`);
    }
    if (node.attrs.role === "slider" && !("aria-valuenow" in node.attrs) && node.tag !== "input") problems.push(`${label} is a slider without aria-valuenow`);
    if (node.tag === "button" && !("type" in node.attrs)) problems.push(`${label} has no type`);
  }
  assert.deepEqual(problems, [], `${where}:\n${problems.join("\n")}`);
  return root;
}

const render = (element: ReactElement): string => renderToStaticMarkup(element);

const detail = (selection: Selection, overrides: Partial<DetailProps> = {}): ReactElement => (
  <DetailPanel projectId={projectPlanned.id} project={projectPlanned} document={planDocument} savedPlan={planDocument.plan} catalog={shown} waveforms={waveforms} sounds={sounds}
    selection={selection} playhead={3} seekVersion={0} job={null} collapsed={false} actions={editable} render={rendering} playerRef={createRef<HTMLVideoElement>()}
    onTime={noop} onSelect={noop} onToggle={noop} {...overrides} />
);

test("the folder list: every folder is a named button with its counts and state", () => {
  const html = render(<FolderList folders={folders.folders} onOpen={noop} busy={null} />);
  const root = auditHtml(html, "folders");
  const buttons = all(root, (node) => node.tag === "button");
  assert.equal(buttons.length, folders.folders.length);
  assert.match(accessibleName(buttons[1]!, root), /vacation.*16 foto · 2 video.*Non analizzata/);
});

test("the settings form: every field has a label and the hints are linked to their fields", () => {
  const html = render(<SettingsForm project={projectNew} mode="analyze" onSaved={noop} onStarted={noop} ai={aiAvailable} tracks={["brano.wav"]} />);
  const root = auditHtml(html, "settings");
  const fields = all(root, (node) => ["input", "select"].includes(node.tag));
  assert.ok(fields.length >= 12);
  for (const field of fields) assert.ok(accessibleName(field, root), `field ${field.attrs.id}`);
  assert.ok(all(root, (node) => node.tag === "button" && /Analizza/.test(node.children.map((child) => child.text).join(""))).length === 1);
  assert.ok(all(root, (node) => node.tag === "details").length === 1, "the advanced options are collapsed");
});

test("the settings screen of a folder not analyzed yet leads back to the choice of the folder", () => {
  const html = render(<SettingsScreen project={projectNew} mode="analyze" onSaved={noop} onStarted={noop} onChangeFolder={noop} />);
  const root = auditHtml(html, "settings screen");
  assert.equal(all(root, (node) => node.tag === "button" && accessibleName(node, root) === "Cambia cartella").length, 1);
});

test("the settings form of an existing project saves instead of analyzing, and offers to complete an incomplete analysis", () => {
  const incomplete = clone(projectPlanned);
  incomplete.analysis.complete = false;
  incomplete.analysis.files.new_or_changed = 3;
  const html = render(<SettingsForm project={incomplete} mode="edit" onSaved={noop} onStarted={noop} onBack={noop} ai={null} tracks={[]} />);
  auditHtml(html, "settings (edit)");
  assert.match(html, /Salva le impostazioni/);
  assert.match(html, /Completa l&#x27;analisi/);
  assert.match(html, /Torna all&#x27;editor/);
});

for (const tab of ["photos", "videos", "transitions", "music"] as MediaTab[]) {
  test(`the Media panel, ${tab} tab: tabs, groups and items have names`, () => {
    const html = render(<MediaPanel projectId={projectPlanned.id} catalog={shown} document={planDocument} waveforms={waveforms}
      selection={NO_SELECTION} tab={tab} actions={editable} color="black" onTab={noop} onColor={noop} onSelect={noop} />);
    const root = auditHtml(html, `media ${tab}`);
    const tabs = all(root, (node) => node.attrs.role === "tab");
    assert.equal(tabs.length, 4);
    assert.equal(tabs.filter((node) => node.attrs["aria-selected"] === "true").length, 1);
    assert.equal(all(root, (node) => node.attrs.role === "tabpanel").length, 1);
  });
}

test("a thumbnail says its score, whether it is in the timeline and how many similar photos there are", () => {
  const html = render(<MediaPanel projectId={projectPlanned.id} catalog={shown} document={planDocument} waveforms={waveforms}
    selection={NO_SELECTION} tab="photos" actions={editable} color="black" onTab={noop} onColor={noop} onSelect={noop} />);
  const root = parseHtml(html);
  const used = all(root, (node) => node.tag === "button" && /Nella timeline/.test(node.attrs["aria-label"] ?? ""));
  assert.ok(used.length > 0);
  assert.match(used[0]?.attrs["aria-label"] ?? "", /^Foto .*\.jpg, punteggio 0,\d\d, Nella timeline/);
});

test("the photo tab shows the threshold slider with its value and the groups collapse", () => {
  const html = render(<MediaPanel projectId={projectPlanned.id} catalog={shown} document={planDocument} waveforms={waveforms}
    selection={NO_SELECTION} tab="photos" actions={editable} color="black" onTab={noop} onColor={noop} onSelect={noop} />);
  assert.match(html, /Soglia di interesse/);
  assert.match(html, /≥ 0,00/);
  assert.match(html, /Comprimi tutto/);
  assert.match(html, /aria-expanded="true"/);
  assert.match(html, /aria-expanded="false"/, "the discarded group starts collapsed");
});

const selections: [string, Selection][] = [
  ["the whole timeline", NO_SELECTION],
  ["a photo of the plan", { kind: "element", id: planDocument.plan.elements.find((element) => element.type === "photo")!.id }],
  ["a moment of the plan", { kind: "element", id: planDocument.plan.elements.find((element) => element.type === "video")!.id }],
  ["a candidate that is not in the plan", { kind: "candidate", id: catalog.photos.find((item) => item.status !== "selected")!.id }],
  ["a video", { kind: "video", media: catalog.videos[0]!.media }],
  ["a point of a moment of a video", { kind: "moment", media: catalog.videos[1]!.media, at: 1 }],
  ["a transition of the library", { kind: "library", type: "fade_in" }],
  ["a transition on a clip", (() => { const element = planDocument.plan.elements.find((entry) => entry.effects.length > 0)!; return { kind: "effect", element: element.id, id: element.effects[0]!.id } as Selection; })()],
  ["a track", { kind: "track", file: "brano.wav" }],
  ["a part of the music", { kind: "part", track: 0, part: 1 }],
];
for (const [name, selection] of selections) {
  test(`the Detail panel for ${name} has a title, named controls and a help text`, () => {
    const html = render(detail(selection));
    const root = auditHtml(html, `detail ${name}`);
    assert.ok(all(root, (node) => node.tag === "h2").length === 1);
    assert.match(html, /Come funziona/);
  });
}

test("the Detail panel collapses to its button", () => {
  const html = render(detail(NO_SELECTION, { collapsed: true }));
  const root = auditHtml(html, "detail collapsed");
  assert.equal(all(root, (node) => node.tag === "button").length, 1);
  assert.match(html, /aria-expanded="false"/);
});

test("the whole-timeline summary shows duration against the request, the counts and the preview state", () => {
  const html = render(detail(NO_SELECTION));
  assert.match(html, /0:44 di 0:45/);
  assert.match(html, /Foto/);
  assert.match(html, /Non c&#x27;è ancora un&#x27;anteprima/);
  const withPreview = clone(projectPlanned);
  withPreview.preview = { present: true, name: "memories_preview", modified: "2026-11-15T10:06:14+00:00", outdated: true };
  const preview = render(detail(NO_SELECTION, { project: withPreview }));
  auditHtml(preview, "detail with preview");
  assert.match(preview, /\/api\/projects\/vacation-1b24e0c1\/video\/memories_preview/);
  assert.match(preview, /non è aggiornata/);
});

test("the timeline: ruler as a slider, clips and parts as named buttons, legend F and V", () => {
  const html = render(<Timeline projectId={projectPlanned.id} document={planDocument} catalog={catalog} sounds={sounds} waveforms={waveforms} selection={NO_SELECTION}
    playhead={12} actions={editable} onSelect={noop} onSeek={noop} />);
  const root = auditHtml(html, "timeline");
  const ruler = all(root, (node) => node.attrs.role === "slider" && node.attrs.class === "ruler")[0];
  assert.equal(ruler?.attrs["aria-valuenow"], "12");
  assert.equal(ruler?.attrs["aria-valuetext"], "Posizione 0:12");
  const clips = all(root, (node) => node.tag === "button" && node.parent?.attrs.class?.startsWith("clip") === true);
  assert.ok(clips.length >= planDocument.plan.elements.length);
  assert.match(accessibleName(clips[0]!, root), /^Clip 1: foto, \d+,\d s/);
  assert.match(html, /F = foto · V = video/);
  assert.match(html, /0:44 \/ 0:45/);
  assert.match(html, /Mostra tutta la musica/);
  assert.equal(all(root, (node) => node.tag === "button" && node.attrs["aria-pressed"] !== undefined && /Parte/.test(node.attrs["aria-label"] ?? "")).length, 2);
});

test("an empty timeline says so", () => {
  const empty = clone(planDocument);
  empty.plan.elements = [];
  empty.plan.music = undefined;
  empty.duration = 0;
  const html = render(<Timeline projectId="p" document={empty} catalog={catalog} sounds={sounds} waveforms={new Map()} selection={NO_SELECTION} playhead={0} actions={editable} onSelect={noop} onSeek={noop} />);
  auditHtml(html, "empty timeline");
  assert.match(html, /La timeline è vuota/);
  assert.match(html, /Nessuna musica\. Trascina qui un brano/);
});

test("the top bar names the project and the state of the analysis", () => {
  const html = render(<TopBar project={projectPlanned} catalog={catalog} requested={30} working={false} onChangeFolder={noop} onSettings={noop} />);
  auditHtml(html, "top bar");
  assert.match(html, /Analisi completata · 16 foto · 2 video/);
  assert.match(html, /Cambia cartella/);
  assert.match(html, /Impostazioni/);
  assert.doesNotMatch(html, /<select/, "no language selector with a single catalog");
});

test("the progress screen renders before the first poll answers", () => {
  auditHtml(render(<ProgressScreen projectId="p" onDone={noop} onBack={noop} />), "progress");
});

// --- editing (U5) ---

const firstPhoto = planDocument.plan.elements.find((element) => element.type === "photo")!;
const firstMoment = planDocument.plan.elements.find((element) => element.type === "video")!;
const timelineWith = (selection: Selection, actions = editable) => render(
  <Timeline projectId={projectPlanned.id} document={planDocument} catalog={catalog} sounds={sounds} waveforms={waveforms} selection={selection} playhead={0}
    actions={actions} onSelect={noop} onSeek={noop} />);

test("a selected photo shows two handles that announce its duration and its limits", () => {
  const root = auditHtml(timelineWith({ kind: "element", id: firstPhoto.id }), "timeline with a photo selected");
  const handles = all(root, (node) => node.attrs.role === "separator");
  assert.equal(handles.length, 2);
  assert.deepEqual(handles.map((node) => node.attrs["aria-label"]), ["Durata della foto: bordo sinistro", "Durata della foto: bordo destro"]);
  for (const handle of handles) {
    assert.deepEqual([handle.attrs["aria-valuenow"], handle.attrs["aria-valuemin"], handle.attrs["aria-valuemax"], handle.attrs.tabindex], [String(firstPhoto.duration), "1", "30", "0"]);
    assert.match(handle.attrs["aria-valuetext"] ?? "", /^\d+,\d s$/);
  }
});

test("a moment, nothing selected or a read-only plan have no duration handles", () => {
  for (const [name, html] of [
    ["a moment", timelineWith({ kind: "element", id: firstMoment.id })],
    ["nothing", timelineWith(NO_SELECTION)],
    ["a read-only plan", timelineWith({ kind: "element", id: firstPhoto.id }, readOnly)],
  ] as const) assert.equal(all(auditHtml(html, name), (node) => node.attrs.role === "separator").length, 0, name);
});

test("the clips can be dragged to be reordered, unless the plan is read-only", () => {
  const draggable = (html: string) => all(parseHtml(html), (node) => node.attrs.draggable === "true" && /clip__grab/.test(node.attrs.class ?? "")).length;
  assert.equal(draggable(timelineWith(NO_SELECTION)), planDocument.plan.elements.length);
  assert.equal(draggable(timelineWith(NO_SELECTION, readOnly)), 0);
});

test("the Detail panel of a photo has a duration slider with the server's range and the buttons that do not need a drag", () => {
  const root = auditHtml(render(detail({ kind: "element", id: firstPhoto.id })), "detail photo");
  const slider = all(root, (node) => node.tag === "input" && node.attrs.type === "range")[0]!;
  assert.deepEqual([slider.attrs.min, slider.attrs.max, slider.attrs.step, slider.attrs["aria-valuetext"]], ["1", "30", "0.1", "4,5 s"]);
  assert.equal(accessibleName(slider, root), "Durata della foto");
  const buttons = all(root, (node) => node.tag === "button").map((node) => accessibleName(node, root));
  for (const name of ["Sposta prima", "Sposta dopo", "Rimuovi dalla timeline", "Nascondi la foto"]) assert.ok(buttons.includes(name), name);
  const first = all(root, (node) => node.tag === "button" && accessibleName(node, root) === "Sposta prima")[0]!;
  assert.ok("disabled" in first.attrs, "the first clip cannot move earlier");
});

test("the Detail panel of a moment has its start and its end, inside the bounds of the server", () => {
  const root = auditHtml(render(detail({ kind: "element", id: firstMoment.id })), "detail moment");
  const sliders = all(root, (node) => node.tag === "input" && node.attrs.type === "range");
  assert.deepEqual(sliders.map((node) => accessibleName(node, root)), ["Inizio del momento", "Fine del momento"]);
  assert.deepEqual(sliders.map((node) => [node.attrs.min, node.attrs.max]), [["0", String((firstMoment.end ?? 0) - 1)], [String((firstMoment.start ?? 0) + 1), "12"]]);
  assert.match(render(detail({ kind: "element", id: firstMoment.id })), /Elimina il momento/);
});

test("a read-only plan offers no edit control in the Detail panel", () => {
  for (const selection of [{ kind: "element", id: firstPhoto.id }, { kind: "candidate", id: catalog.photos.find((item) => item.status !== "selected")!.id }, { kind: "video", media: catalog.videos[0]!.media }, { kind: "moment", media: catalog.videos[1]!.media, at: 1 }] as Selection[]) {
    const html = render(detail(selection, { actions: readOnly }));
    const root = auditHtml(html, "detail read-only");
    assert.equal(all(root, (node) => node.tag === "input" && node.attrs.type === "range").length, 0);
    assert.match(html, /in sola lettura/);
    assert.doesNotMatch(html, /Aggiungi alla timeline|Aggiungi qui alla timeline|Elimina il momento|Rimuovi dalla timeline|Nascondi la foto|Aggiungi tutti i momenti/);
  }
});

test("a candidate offers to add it or hide it, a hidden one to restore it", () => {
  const free = catalog.photos.find((item) => item.discard !== null && item.status === "discarded")!;
  const hidden = catalog.photos.find((item) => item.status === "excluded")!;
  const names = (id: string) => { const root = parseHtml(render(detail({ kind: "candidate", id }))); return all(root, (node) => node.tag === "button").map((node) => accessibleName(node, root)); };
  assert.ok(names(free.id).includes("Aggiungi alla timeline") && names(free.id).includes("Nascondi la foto"));
  assert.ok(names(hidden.id).includes("Ripristina") && !names(hidden.id).includes("Aggiungi alla timeline"));
});

// --- the detail of a video moment ---

const buttonNames = (root: HtmlNode) => all(root, (node) => node.tag === "button").map((node) => accessibleName(node, root));
const buttonNamed = (root: HtmlNode, name: string) => all(root, (node) => node.tag === "button" && accessibleName(node, root) === name)[0]!;

/** The Detail panel after a test changed the plan or the catalog. */
const detailWith = (selection: Selection, change: (doc: typeof planDocument, found: typeof catalog) => void) => {
  const doc = clone(planDocument);
  const found = clone(catalog);
  change(doc, found);
  return render(detail(selection, { document: doc, catalog: withPlan(found, doc.plan) }));
};

test("a point of a moment offers to add there or delete the moment, and plays the whole of it", () => {
  const { media } = catalog.videos[1]!;
  const html = render(detail({ kind: "moment", media, at: 1 }));
  const root = auditHtml(html, "detail of a moment");
  const names = buttonNames(root);
  assert.ok(names.includes("Aggiungi qui alla timeline") && names.includes("Elimina il momento"), names.join());
  assert.equal(all(root, (node) => node.tag === "video")[0]?.attrs.src, `/api/projects/${projectPlanned.id}/stretch/${media}?start=0&end=12`);
  assert.match(html, /0:00 – 0:12/);
  assert.match(html, /Aggiunge circa sei secondi attorno a 0:01\./);
  assert.match(html, /quella tratteggiata si può aggiungere/);
});

test("a moment with a clip is partly in the timeline and offers no place to add where the clip is", () => {
  const { media } = catalog.videos[0]!;
  const addHere = (at: number) => buttonNamed(parseHtml(render(detail({ kind: "moment", media, at }))), "Aggiungi qui alla timeline");
  assert.match(render(detail({ kind: "moment", media, at: 1 })), /In parte nella timeline/);
  assert.ok(!("disabled" in addHere(1).attrs));
  assert.ok("disabled" in addHere(5).attrs, "the clip runs from 4.25 to 7.75");
});

test("a discarded part of a video says why and is added whole", () => {
  const { media } = catalog.videos[1]!;
  const html = detailWith({ kind: "moment", media, at: 9 }, (_, found) => { found.videos[1]!.moments[2]!.discard = { reason: "mostly_black", detail: null }; });
  const root = auditHtml(html, "detail of a discarded part");
  const names = buttonNames(root);
  assert.ok(names.includes("Aggiungi alla timeline") && !names.includes("Aggiungi qui alla timeline"), names.join());
  assert.match(html, /Scartata: quasi tutta nera/);
  assert.match(html, /\/stretch\/[0-9a-f]+\?start=8&amp;end=12/);
  assert.match(html, /non ha superato i filtri dell&#x27;analisi/);
  assert.doesNotMatch(html, /quella tratteggiata/, "the help of a moment is about another part of the bar");
});

test("a point that nothing of the bar holds shows the summary", () => {
  for (const selection of [{ kind: "moment", media: catalog.videos[1]!.media, at: 40 }, { kind: "moment", media: "gone", at: 1 }] as Selection[]) {
    assert.match(render(detail(selection)), /0:44 di 0:45/);
  }
});

test("the video panel lists and counts the moments of the bar, adds them all or a new one, and lists no deleted one", () => {
  const video = catalog.videos[1]!;
  const html = detailWith({ kind: "video", media: video.media }, (doc) => { doc.plan.excluded.push({ source: video.source, start: 4, end: 8, reason: "user" }); });
  const root = auditHtml(html, "detail video");
  for (const text of ["Aggiungi tutti i momenti", "Aggiungi un momento", "Un clic su un punto vuoto", "2 momenti"]) assert.match(html, new RegExp(text));
  assert.deepEqual(buttonNames(root).filter((name) => /^\d:\d\d – /.test(name)), ["0:00 – 0:04 · 0,68 · disponibile", "0:08 – 0:12 · 0,67 · disponibile"]);
  assert.doesNotMatch(html, /Ripristina i momenti eliminati/, "deleted moments are not brought back");
});

test("a video whose only moment has its clip has nothing left to add in one go", () => {
  const root = parseHtml(render(detail({ kind: "video", media: catalog.videos[0]!.media })));
  assert.ok("disabled" in buttonNamed(root, "Aggiungi tutti i momenti").attrs);
  assert.deepEqual(buttonNames(root).filter((name) => /^\d:\d\d – /.test(name)), ["0:00 – 0:12 · 0,71 · nella timeline"]);
});

const mediaTab = (tab: MediaTab, actions = editable, view = shown) => render(
  <MediaPanel projectId={projectPlanned.id} catalog={view} document={planDocument} waveforms={waveforms} selection={NO_SELECTION}
    tab={tab} actions={actions} color="black" onTab={noop} onColor={noop} onSelect={noop} />);

test("every photo can be hidden or restored with a named button, and a group can be added whole", () => {
  const html = mediaTab("photos");
  const root = auditHtml(html, "photos with actions");
  const names = all(root, (node) => node.tag === "button").map((node) => accessibleName(node, root));
  assert.ok(names.some((name) => /^Nascondi la foto IMG_\d+\.jpg$/.test(name)));
  assert.ok(!names.some((name) => /^Aggiungi alla timeline le foto del gruppo/.test(name)), "every photo of the fixture is already in the timeline");
  const spare = clone(shown);
  spare.photos.forEach((photo) => { if (photo.status === "selected") photo.status = "available"; });
  const rootSpare = auditHtml(mediaTab("photos", editable, spare), "photos with something to add");
  const addAll = all(rootSpare, (node) => node.tag === "button" && /^Aggiungi alla timeline le foto del gruppo/.test(node.attrs["aria-label"] ?? ""));
  assert.ok(addAll.length >= 1);
  assert.equal(all(parseHtml(mediaTab("photos", readOnly, spare)), (node) => /^Aggiungi alla timeline le foto/.test(node.attrs["aria-label"] ?? "")).length, 0);
  const hidden = all(root, (node) => node.tag === "button" && /^Ripristina la foto/.test(node.attrs["aria-label"] ?? ""));
  assert.equal(hidden.length, 0, "the hidden group starts collapsed");
  assert.equal(all(parseHtml(mediaTab("photos", readOnly)), (node) => node.tag === "button" && /^(Nascondi|Ripristina) la foto/.test(node.attrs["aria-label"] ?? "")).length, 0);
  assert.equal(all(parseHtml(mediaTab("photos", readOnly)), (node) => node.attrs.draggable === "true").length, 0);
});

test("the photos that can be added are draggable, the ones in the timeline are not", () => {
  const spare = clone(shown);
  spare.photos.forEach((photo, index) => { photo.status = index % 2 === 0 ? "available" : "selected"; photo.discard = null; });
  const cells = all(parseHtml(mediaTab("photos", editable, spare)), (node) => node.tag === "li" && node.attrs.class === "thumbcell");
  assert.ok(cells.length > 0);
  assert.ok(cells.some((cell) => cell.attrs.draggable === "true") && cells.some((cell) => cell.attrs.draggable !== "true"));
});

const hitNames = (root: HtmlNode) => all(root, (node) => node.attrs.class === "moment__hit").map((node) => accessibleName(node, root));
const boxes = (root: HtmlNode) => all(root, (node) => node.attrs.class?.startsWith("moment ") === true);

/** The Videos tab for a plan where the only clip of the first video has another range (and the video another length). */
const barWith = (range: { start: number; end: number }, length = 12, selection: Selection = NO_SELECTION) => {
  const doc = clone(planDocument);
  Object.assign(doc.plan.elements.find((element) => element.type === "video")!, range, { duration: range.end - range.start });
  const videos = clone(catalog);
  videos.videos[0]!.duration = length;
  return parseHtml(render(<MediaPanel projectId={projectPlanned.id} catalog={withPlan(videos, doc.plan)} document={doc} waveforms={waveforms}
    selection={selection} tab="videos" actions={editable} color="black" onTab={noop} onColor={noop} onSelect={noop} />));
};

test("the bar of a video has a box per moment and one per clip, handles on the clips and drags on the moments", () => {
  const root = auditHtml(mediaTab("videos"), "videos with handles");
  const handles = all(root, (node) => node.attrs.role === "separator");
  assert.equal(handles.length, 2, "one clip of the first video: a start and an end");
  assert.deepEqual(handles.map((node) => node.attrs["aria-valuenow"]), [String(firstMoment.start), String(firstMoment.end)]);
  assert.match(handles[0]!.attrs["aria-label"] ?? "", /^Inizio del momento: VID_0000\.mp4$/);
  assert.deepEqual(boxes(root).map((node) => [node.attrs.class, node.attrs.draggable === "true"]), [["moment moment--available", true], ["moment moment--selected", false]]);
  assert.deepEqual(hitNames(root), ["Momento da 0:00 a 0:12, disponibile", `Nella timeline da ${clock(firstMoment.start ?? 0)} a ${clock(firstMoment.end ?? 0)}`]);
  assert.equal(all(parseHtml(mediaTab("videos", readOnly)), (node) => node.attrs.role === "separator").length, 0);
  assert.equal(boxes(parseHtml(mediaTab("videos", readOnly))).filter((node) => node.attrs.draggable === "true").length, 0);
  const addable = all(root, (node) => /^Aggiungi alla timeline i momenti non usati/.test(node.attrs["aria-label"] ?? ""));
  assert.deepEqual(addable.map((node) => node.attrs["aria-label"]), ["Aggiungi alla timeline i momenti non usati di VID_0001.mp4"], "the moment of the first video has its clip");
});

test("a video whose free moments are too short for a clip does not offer to add them", () => {
  const video = catalog.videos[1]!;
  const sliver = (doc: typeof planDocument) => { doc.plan.excluded.push({ source: video.source, start: 0, end: 11.5, reason: "user" }); };
  const doc = clone(planDocument);
  sliver(doc);
  const tab = parseHtml(mediaTab("videos", editable, withPlan(catalog, doc.plan)));
  assert.equal(all(tab, (node) => /^Aggiungi alla timeline i momenti non usati/.test(node.attrs["aria-label"] ?? "")).length, 0);
  assert.equal(all(tab, (node) => node.attrs.class === "video__row" && node.attrs.draggable === "true").length, 0);
  assert.ok("disabled" in buttonNamed(parseHtml(detailWith({ kind: "video", media: video.media }, sliver)), "Aggiungi tutti i momenti").attrs);
});

test("a selected point of a video marks the moment that holds it", () => {
  const root = barWith({ start: 4, end: 8 }, 12, { kind: "moment", media: catalog.videos[0]!.media, at: 1 });
  assert.equal(all(root, (node) => node.attrs.class === "moment moment--available is-selected").length, 1);
  assert.equal(all(root, (node) => node.attrs.class === "moment__hit" && node.attrs["aria-pressed"] === "true").length, 1);
});

test("a moment its clip covers whole keeps its frame and has no button of its own", () => {
  const root = barWith({ start: 0, end: 12 });
  assert.deepEqual(boxes(root).map((node) => node.attrs.class), ["moment moment--available", "moment moment--selected"]);
  assert.deepEqual(hitNames(root), ["Nella timeline da 0:00 a 0:12"]);
});

test("on a long video the boxes keep their real width and the bar scrolls", () => {
  const root = barWith({ start: 4, end: 7 }, 600);
  assert.match(all(root, (node) => node.attrs.class === "momentbar")[0]!.attrs.style ?? "", /min-width:2400px/);
  assert.match(all(root, (node) => node.attrs.class === "moment moment--selected")[0]!.attrs.style ?? "", /width:0\.5%/);
});

test("the top bar has undo and redo with their shortcuts, and says whether the plan is saved", () => {
  const bar = (edit: Partial<EditBar>) => render(<TopBar project={projectPlanned} catalog={catalog} requested={30} working={false}
    edit={{ canUndo: true, canRedo: false, onUndo: noop, onRedo: noop, save: "saved", readOnly: false, ...edit }} onChangeFolder={noop} onSettings={noop} />);
  const html = bar({});
  const root = auditHtml(html, "top bar with editing");
  const undo = all(root, (node) => node.tag === "button" && node.attrs["aria-label"] === "Annulla (Ctrl+Z)")[0]!;
  const redo = all(root, (node) => node.tag === "button" && node.attrs["aria-label"] === "Ripeti (Ctrl+Maiusc+Z)")[0]!;
  assert.deepEqual(["disabled" in undo.attrs, "disabled" in redo.attrs], [false, true]);
  assert.match(html, /Salvato/);
  assert.match(bar({ save: "unsaved" }), /Modifiche da salvare/);
  assert.match(bar({ save: "saving" }), /Salvataggio…/);
  assert.match(bar({ save: "conflict" }), /Piano cambiato altrove/);
  assert.match(bar({ readOnly: true }), /Sola lettura/);
  assert.ok("disabled" in all(parseHtml(bar({ readOnly: true })), (node) => node.attrs["aria-label"] === "Annulla (Ctrl+Z)")[0]!.attrs);
});

test("the notice after a removal has an undo button and a close button", () => {
  const html = render(<Toast text="Elemento rimosso" undo="Annulla" onUndo={noop} closeLabel="Chiudi l'avviso" onClose={noop} />);
  const root = auditHtml(html, "toast");
  assert.equal(all(root, (node) => node.tag === "button").length, 2);
  assert.equal(all(root, (node) => node.attrs.role === "status").length, 1);
  assert.equal(all(parseHtml(render(<Toast text="x" closeLabel="Chiudi" onClose={noop} />)), (node) => node.tag === "button").length, 1, "a notice that only informs");
});

test("the confirmation of a regeneration says that a copy is kept and, with edits, what is not chosen again; the settings offer it", () => {
  const plain = render(<RegenerateDialog edited={false} working={false} onConfirm={noop} onCancel={noop} />);
  const edited = render(<RegenerateDialog edited working={false} onConfirm={noop} onCancel={noop} />);
  const root = auditHtml(edited, "regenerate");
  assert.equal(root.children[0]?.attrs.role, "alertdialog");
  assert.match(plain, /plan_history/);
  assert.doesNotMatch(plain, /nascoste e i momenti eliminati/);
  assert.match(edited, /plan_history/);
  assert.match(edited, /nascoste e i momenti eliminati/);
  assert.equal(all(root, (node) => node.tag === "button").length, 2);
  const settings = render(<SettingsForm project={projectPlanned} mode="edit" onSaved={noop} onStarted={noop} ai={null} tracks={[]} />);
  assert.match(settings, /Rigenera il piano…/);
  assert.doesNotMatch(settings, /Rigenerare il piano\?/, "the confirmation appears on the click");
});

test("the editor renders its panels on the plan of the server, saved, with its three regions named", () => {
  const html = render(<Workspace project={projectPlanned} initial={planDocument} catalog={catalog} incomplete={false}
    onSaved={noop} onJobDone={noop} onReload={noop} onChangeFolder={noop} onSettings={noop} />);
  const root = auditHtml(html, "workspace");
  assert.ok(all(root, (node) => node.attrs["aria-labelledby"] === "media-title").length === 1);
  assert.ok(all(root, (node) => node.attrs["aria-labelledby"] === "detail-title").length === 1);
  assert.ok(all(root, (node) => node.tag === "section" && node.attrs["aria-label"] === "Timeline finale").length === 1);
  assert.match(html, /Salvato/);
  assert.doesNotMatch(html, /alertdialog/);
  const busy = clone(projectPlanned);
  busy.busy = true;
  assert.match(render(<Workspace project={busy} initial={planDocument} catalog={catalog} incomplete={false} onSaved={noop} onJobDone={noop} onReload={noop} onChangeFolder={noop} onSettings={noop} />), /Sola lettura/);
});


// --- transitions and music (U6) ---

const allEffects = planDocument.plan.elements.flatMap((element) => element.effects.map((effect) => ({ element, effect })));
const dip = allEffects.find(({ effect }) => effect.type === "dip")!;
const fadeIn = allEffects.find(({ effect }) => effect.type === "fade_in")!;
const fadeOut = allEffects.find(({ effect }) => effect.type === "fade_out")!;
const effectSelection = ({ element, effect }: (typeof allEffects)[number]): Selection => ({ kind: "effect", element: element.id, id: effect.id });

test("the transitions on the clips can be dragged, and so can the track names of the music lane, unless the plan is read-only", () => {
  const draggable = (html: string, pattern: RegExp) => all(parseHtml(html), (node) => node.attrs.draggable === "true" && pattern.test(node.attrs.class ?? "")).length;
  const tracks = planDocument.plan.music?.tracks.length ?? 0;
  assert.equal(draggable(timelineWith(NO_SELECTION), /clip__fxwrap/), allEffects.length);
  assert.equal(draggable(timelineWith(NO_SELECTION), /track__tab/), tracks);
  assert.equal(draggable(timelineWith(NO_SELECTION, readOnly), /clip__fxwrap|track__tab/), 0);
});

test("a selected dip shows two handles that announce their time and keep to the free space; a fade-in keeps its start on the edge of the clip", () => {
  const dipRoot = auditHtml(timelineWith(effectSelection(dip)), "timeline with a dip selected");
  const handles = all(dipRoot, (node) => node.attrs.role === "separator");
  assert.deepEqual(handles.map((node) => node.attrs["aria-label"]), ["Transizione: inizio", "Transizione: fine"]);
  assert.ok(handles.every((node) => !("aria-disabled" in node.attrs) && node.attrs.tabindex === "0"));
  const [start, end] = handles;
  assert.equal(start?.attrs["aria-valuenow"], String(dip.effect.offset));
  assert.equal(end?.attrs["aria-valuenow"], String(dip.effect.offset + dip.effect.duration));
  assert.ok(Number(start?.attrs["aria-valuemin"]) <= dip.effect.offset && Number(end?.attrs["aria-valuemax"]) <= dip.element.duration);

  const fadeRoot = auditHtml(timelineWith(effectSelection(fadeIn)), "timeline with a fade-in selected");
  const [fixed, free] = all(fadeRoot, (node) => node.attrs.role === "separator");
  assert.ok("aria-disabled" in (fixed?.attrs ?? {}) && fixed?.attrs.tabindex === "-1", "the start of a fade-in is the start of the clip");
  assert.ok(!("aria-disabled" in (free?.attrs ?? {})));
  const [, closing] = all(auditHtml(timelineWith(effectSelection(fadeOut)), "fade-out selected"), (node) => node.attrs.role === "separator");
  assert.ok("aria-disabled" in (closing?.attrs ?? {}), "the end of a fade-out is the end of the clip");
  assert.equal(all(parseHtml(timelineWith(effectSelection(dip), readOnly)), (node) => node.attrs.role === "separator").length, 0);
});

test("a part of the music is a named button; the plan without music has no part and no track name", () => {
  const root = auditHtml(timelineWith(NO_SELECTION), "music lane");
  assert.equal(all(root, (node) => node.tag === "button" && /^Parte \d+ di brano\.wav/.test(node.attrs["aria-label"] ?? "")).length, 2);
  assert.ok(buttonNames(root).some((name) => /silenziata/i.test(name)), "the muted part says so");
  assert.match(timelineWith(NO_SELECTION), /Taglia la musica qui/);
  const bare = clone(planDocument);
  bare.plan.music = undefined;
  const html = render(<Timeline projectId="p" document={bare} catalog={catalog} sounds={sounds} waveforms={new Map()} selection={NO_SELECTION} playhead={0} actions={editable} onSelect={noop} onSeek={noop} />);
  auditHtml(html, "music lane without music");
  assert.doesNotMatch(html, /Taglia la musica qui|track__tab/);
});

test("the cut of the music is off where the playhead is not on a part, and in a read-only plan", () => {
  const cutButton = (html: string) => {
    const root = parseHtml(html);
    return all(root, (node) => node.tag === "button" && accessibleName(node, root) === "Taglia la musica qui")[0];
  };
  const at = (time: number, actions = editable) => render(<Timeline projectId="p" document={planDocument} catalog={catalog} sounds={sounds} waveforms={waveforms} selection={NO_SELECTION} playhead={time} actions={actions} onSelect={noop} onSeek={noop} />);
  assert.ok(!("disabled" in (cutButton(at(5))?.attrs ?? { disabled: "" })));
  assert.ok("disabled" in (cutButton(at(25))?.attrs ?? {}), "the music ends at 20 s");
  assert.ok("disabled" in (cutButton(at(5, readOnly))?.attrs ?? {}));
});

test("a clip offers the transitions without a drag", () => {
  const root = auditHtml(render(detail({ kind: "element", id: planDocument.plan.elements[0]!.id })), "detail first clip");
  const names = ["Da colore all'inizio", "A colore alla fine", "Passaggio per un colore qui"];
  for (const name of names) assert.ok(buttonNames(root).includes(name), name);
  const state = (name: string) => "disabled" in all(root, (node) => node.tag === "button" && accessibleName(node, root) === name)[0]!.attrs;
  assert.ok(!state("Da colore all'inizio") && !state("A colore alla fine") && !state("Passaggio per un colore qui"));
  const readOnlyHtml = render(detail({ kind: "element", id: planDocument.plan.elements[0]!.id }, { actions: readOnly }));
  for (const name of names) assert.ok(!readOnlyHtml.includes(name), `${name} in a read-only plan`);
});

test("the Detail panel of a transition has its duration and start sliders, a remove button and the keys", () => {
  const root = auditHtml(render(detail(effectSelection(dip))), "detail dip");
  const sliders = all(root, (node) => node.tag === "input" && node.attrs.type === "range");
  assert.deepEqual(sliders.map((node) => accessibleName(node, root)), ["Durata", "Inizia a"]);
  assert.ok(sliders.every((node) => !("disabled" in node.attrs)));
  assert.ok(buttonNames(root).includes("Rimuovi la transizione"));
  assert.match(render(detail(effectSelection(dip))), /frecce ±0,1 s per spostarla/);
  const fixed = auditHtml(render(detail(effectSelection(fadeIn))), "detail fade in");
  const [, start] = all(fixed, (node) => node.tag === "input" && node.attrs.type === "range");
  assert.ok("disabled" in (start?.attrs ?? {}), "a fade in begins at the start of its clip");
  assert.match(render(detail(effectSelection(fadeIn))), /per cambiarne la durata/);
  assert.equal(all(parseHtml(render(detail(effectSelection(dip), { actions: readOnly }))), (node) => node.tag === "input").length, 0);
});

test("a transition of the library can be applied to the whole video; the dip has no place", () => {
  for (const type of ["fade_in", "fade_out"] as const) {
    const root = auditHtml(render(detail({ kind: "library", type })), `library ${type}`);
    const apply = all(root, (node) => node.tag === "button" && accessibleName(node, root) === "Applica a tutto il video")[0]!;
    assert.ok(!("disabled" in apply.attrs), type);
  }
  const dipRoot = auditHtml(render(detail({ kind: "library", type: "dip" })), "library dip");
  assert.ok("disabled" in all(dipRoot, (node) => node.tag === "button" && accessibleName(node, dipRoot) === "Applica a tutto il video")[0]!.attrs);
  assert.doesNotMatch(render(detail({ kind: "library", type: "fade_in" }, { actions: readOnly })), /Applica a tutto il video/);
});

test("the Media panel lists the transitions in the order of the spec, and every transition of the library can be dragged", () => {
  const html = mediaTab("transitions");
  const root = auditHtml(html, "transitions tab");
  const items = all(root, (node) => node.tag === "button" && /library__item/.test(node.attrs.class ?? ""));
  assert.deepEqual(items.map((node) => accessibleName(node, root)).map((name) => name.split(/\s{2,}|Durata|toglie/)[0]?.trim()), ["Da colore", "A colore", "Passaggio per un colore"]);
  assert.equal(all(root, (node) => node.attrs.draggable === "true").length, 3);
  assert.equal(all(parseHtml(mediaTab("transitions", readOnly)), (node) => node.attrs.draggable === "true").length, 0);
});

test("the Transitions tab has a labelled search and one button per FFmpeg colour; the colour in use is pressed, and all are off in a read-only plan", () => {
  const root = auditHtml(mediaTab("transitions"), "colours of the transitions tab");
  const list = all(root, (node) => node.tag === "ul" && /colors__list/.test(node.attrs.class ?? ""))[0]!;
  assert.equal(accessibleName(list, root), "Colore delle nuove transizioni");
  const search = all(root, (node) => node.tag === "input" && node.attrs.type === "search")[0]!;
  assert.equal(accessibleName(search, root), "Cerca un colore");
  const items = all(root, (node) => node.tag === "button" && /colors__item/.test(node.attrs.class ?? ""));
  assert.deepEqual(items.map((node) => accessibleName(node, root)), catalog.colors.map((color) => color.name));
  assert.deepEqual(items.filter((node) => node.attrs["aria-pressed"] === "true").map((node) => accessibleName(node, root)), ["Black"]);
  const locked = parseHtml(mediaTab("transitions", readOnly));
  assert.ok(all(locked, (node) => /colors__item/.test(node.attrs.class ?? "")).every((node) => "disabled" in node.attrs));
});

test("the Detail panel of a transition offers its colour, which is named on the timeline; a read-only plan only shows it", () => {
  const root = auditHtml(render(detail(effectSelection(dip))), "detail dip colours");
  assert.equal(all(root, (node) => node.tag === "button" && /colors__item/.test(node.attrs.class ?? "")).length, catalog.colors.length);
  assert.ok(buttonNames(auditHtml(timelineWith(NO_SELECTION), "timeline")).some((name) => /Passaggio per un colore \(black\)/.test(name)));
  assert.doesNotMatch(render(detail(effectSelection(dip), { actions: readOnly })), /colors__item/);
  const coloured = clone(planDocument);
  for (const element of coloured.plan.elements) for (const effect of element.effects) effect.color = "White";
  const html = render(detail(effectSelection(dip), { document: coloured }));
  const pressed = all(parseHtml(html), (node) => /colors__item/.test(node.attrs.class ?? "") && node.attrs["aria-pressed"] === "true");
  assert.equal(pressed.length, 1, "White is the colour in use, found without case");
});

test("the Music tab adds a track with a named button, all of them, and restores what was deleted; the tracks can be dragged", () => {
  const root = auditHtml(mediaTab("music"), "music tab");
  assert.ok(buttonNames(root).includes("Aggiungi al video: brano.wav"));
  assert.equal(all(root, (node) => node.attrs.draggable === "true").length, catalog.music.tracks.length);
  const toolbar = all(root, (node) => node.tag === "button" && ["Aggiungi i brani", "Ripristina le parti eliminate"].includes(accessibleName(node, root)));
  assert.equal(toolbar.length, 2);
  assert.ok(toolbar.every((node) => "disabled" in node.attrs), "the track is in the video and nothing is deleted (it is whole: 20 s of 20 s)");
  const trimmed = clone(planDocument);
  trimmed.plan.music!.tracks[0]!.parts = [{ start: 0, end: 12, muted: false, fade_in: 1, fade_out: 0 }];
  const withGap = render(<MediaPanel projectId="p" catalog={shown} document={trimmed} waveforms={waveforms} selection={NO_SELECTION} tab="music" actions={editable} color="black" onTab={noop} onColor={noop} onSelect={noop} />);
  const rootGap = auditHtml(withGap, "music tab with a deleted stretch");
  assert.ok(!("disabled" in all(rootGap, (node) => node.tag === "button" && accessibleName(node, rootGap) === "Ripristina le parti eliminate")[0]!.attrs));
  const locked = all(parseHtml(mediaTab("music", readOnly)), (node) => node.tag === "button" && ["Aggiungi i brani", "Ripristina le parti eliminate", "Aggiungi al video: brano.wav"].includes(node.attrs["aria-label"] ?? "") || node.attrs.draggable === "true");
  assert.ok(locked.filter((node) => node.attrs.draggable === "true").length === 0);
});

test("the Detail panel of a part of the music has mute, both fades and the shift, inside the bounds, and the buttons that replace the drags", () => {
  const root = auditHtml(render(detail({ kind: "part", track: 0, part: 0 })), "detail part");
  const sliders = all(root, (node) => node.tag === "input" && node.attrs.type === "range");
  assert.deepEqual(sliders.map((node) => accessibleName(node, root)), ["Dissolvenza in entrata", "Dissolvenza in uscita", "Spostamento della musica"]);
  const shift = sliders[2]!;
  assert.deepEqual([shift.attrs.min, shift.attrs.step], [String(planDocument.limits.music!.offset.min), "0.1"]);
  assert.ok(Math.abs(Number(shift.attrs.max) - planDocument.limits.music!.offset.max) < 1e-9, "the shift stops where the server says");
  for (const name of ["Silenzia la parte", "Taglia la musica qui", "Elimina la parte", "Brano prima", "Brano dopo", "Togli il brano dal video", "Riporta la musica all'inizio"]) {
    assert.ok(buttonNames(root).includes(name), name);
  }
  const state = (name: string) => "disabled" in all(root, (node) => node.tag === "button" && accessibleName(node, root) === name)[0]!.attrs;
  assert.ok(state("Brano prima") && state("Brano dopo") && state("Riporta la musica all'inizio"), "one track, not shifted");
  assert.ok(buttonNames(parseHtml(render(detail({ kind: "part", track: 0, part: 1 })))).includes("Riattiva l'audio della parte"), "the second part is muted");
  assert.equal(all(parseHtml(render(detail({ kind: "part", track: 0, part: 0 }, { actions: readOnly }))), (node) => node.tag === "input").length, 0);
});

test("the Detail panel of a track offers to add it, to take it out and to bring back what was deleted", () => {
  const root = auditHtml(render(detail({ kind: "track", file: "brano.wav" })), "detail track");
  for (const name of ["Aggiungi al video", "Togli il brano dal video"]) assert.ok(buttonNames(root).includes(name), name);
  assert.ok(!buttonNames(root).includes("Ripristina le parti eliminate"), "nothing deleted");
  const trimmed = clone(planDocument);
  trimmed.plan.music!.tracks[0]!.parts = [{ start: 0, end: 12, muted: false, fade_in: 1, fade_out: 0 }];
  assert.ok(buttonNames(parseHtml(render(detail({ kind: "track", file: "brano.wav" }, { document: trimmed })))).includes("Ripristina le parti eliminate"));
});

// --- preview and export (U7) ---

const runningJob = (type: JobInfo["type"], changes: Partial<JobInfo> = {}): JobInfo => ({
  id: "job-1", type, name: type === "export" ? "memories" : null, state: "running", started_at: "2026-11-16T10:00:00+00:00", finished_at: null,
  exit: null, plan_revision: projectPlanned.plan.revision, ...changes,
});
const failedJob = (type: JobInfo["type"], key: string, code: number, detail: string | null = null): JobInfo =>
  runningJob(type, { state: "failed", finished_at: "2026-11-16T10:05:00+00:00", exit: { code, key, message: key, detail } });
const progressOf = (job: JobInfo, done = 3, total = 10): StatusResponse => ({
  job, busy: false, progress: { state: "running", phase: "normalizing segments", done, total, eta_seconds: 42, started_at: job.started_at, updated_at: job.started_at },
});
const withJob = (job: JobInfo | null, base: ProjectState = projectPlanned): ProjectState => ({ ...clone(base), job });
const dialog = (project: ProjectState, status: StatusResponse | null = null) => render(
  <ExportDialog project={project} status={status} output={{ width: 1920, height: 1080 }} onClose={noop} onChanged={noop} />);
const controlNames = (root: HtmlNode) => all(root, (node) => node.tag === "button" || node.tag === "a").map((node) => accessibleName(node, root));

test("the top bar has the export button: filled, named, and off with the reason when it cannot start", () => {
  const bar = (reason: "top.export.running" | null) => render(<TopBar project={projectPlanned} catalog={catalog} requested={30} working={false}
    exporting={{ reason, onExport: noop }} onChangeFolder={noop} onSettings={noop} />);
  const ready = auditHtml(bar(null), "top bar with export");
  const button = all(ready, (node) => node.tag === "button" && /Esporta video/.test(accessibleName(node, ready)))[0]!;
  assert.match(button.attrs.class ?? "", /btn--primary/);
  assert.ok(!("disabled" in button.attrs));
  const blocked = auditHtml(bar("top.export.running"), "top bar with export off");
  const off = all(blocked, (node) => node.tag === "button" && /Esporta video/.test(accessibleName(node, blocked)))[0]!;
  assert.ok("disabled" in off.attrs);
  assert.match(off.attrs.title ?? "", /Un altro lavoro è in corso/);
});

test("the top bar says which job runs and marks an outdated preview", () => {
  const html = render(<TopBar project={projectPlanned} catalog={catalog} requested={30} working jobType="export" previewOutdated
    onChangeFolder={noop} onSettings={noop} />);
  auditHtml(html, "top bar with a job");
  assert.match(html, /Esportazione in corso/);
  assert.match(html, /Anteprima non aggiornata/);
});

test("the export dialog asks for a name and warns before replacing a file", () => {
  const html = dialog(projectRendered);
  const root = auditHtml(html, "export form");
  assert.equal(all(root, (node) => node.tag === "dialog")[0]?.attrs["aria-labelledby"] !== undefined, true);
  const field = all(root, (node) => node.tag === "input")[0]!;
  assert.equal(accessibleName(field, root), "Nome del file");
  assert.equal(field.attrs.value, "memories", "the name of the last export is offered again");
  assert.match(html, /memories\.mp4/);
  assert.match(html, /1920×1080/);
  assert.match(html, /Esiste già un video con questo nome/);
  assert.ok(controlNames(root).includes("Avvia l'esportazione") && controlNames(root).includes("Annulla"));
  const fresh = dialog(projectPlanned);
  assert.doesNotMatch(fresh, /Esiste già/);
  assert.match(fresh, /value="memories"/);
});

test("the export dialog shows the progress with a stop button while the job runs", () => {
  const job = runningJob("export", { name: "trip" });
  const html = dialog(withJob(job), progressOf(job));
  const root = auditHtml(html, "export running");
  assert.match(html, /Esportazione di «trip\.mp4»/);
  const bar = all(root, (node) => node.attrs.role === "progressbar")[0]!;
  assert.deepEqual([bar.attrs["aria-valuenow"], bar.attrs["aria-valuemax"]], ["3", "10"]);
  assert.match(html, /preparazione delle clip/);
  assert.match(html, /Tempo rimasto: circa 0:42/);
  assert.ok(controlNames(root).includes("Ferma"));
  assert.match(html, /Puoi continuare a modificare/);
  const stopping = runningJob("export", { name: "trip", state: "stopping" });
  const stoppingRoot = auditHtml(dialog(withJob(stopping), progressOf(stopping)), "export stopping");
  assert.ok(!controlNames(stoppingRoot).includes("Ferma"), "already stopping");
});

test("a save after the export started is flagged while it runs", () => {
  const job = runningJob("export", { plan_revision: "an-older-version" });
  assert.match(dialog(withJob(job), progressOf(job)), /usa la versione di prima/);
});

test("a dialog opened after an export finished shows the form, not the old result", () => {
  const old = runningJob("export", { name: "memories", state: "done", plan_revision: projectRendered.plan.revision });
  const html = dialog(withJob(old, projectRendered), { job: old, progress: null, busy: false });
  assert.doesNotMatch(html, /Il video è pronto/);
  assert.match(html, /Avvia l&#x27;esportazione/);
});

test("the result of an export started in the dialog: path relative to the work folder, size and download", () => {
  // The dialog that started the job keeps its id; here the job shown is the one it started.
  const done = runningJob("export", { name: "memories", state: "done", plan_revision: projectRendered.plan.revision });
  const html = renderStarted(done, withJob(done, projectRendered));
  const root = auditHtml(html, "export done");
  assert.match(html, /Il video è pronto/);
  assert.match(html, /projects\/vacation-1b24e0c1\/memories\.mp4, nella cartella di lavoro/);
  assert.match(html, /Dimensione: \d/);
  const download = all(root, (node) => node.tag === "a" && /Scarica il video/.test(accessibleName(node, root)))[0]!;
  assert.equal(download.attrs.href, "/api/projects/vacation-1b24e0c1/video/memories?download=1");
  assert.ok("download" in download.attrs);
  const changed = withJob({ ...done, plan_revision: "an-older-version" }, projectRendered);
  assert.match(renderStarted({ ...done, plan_revision: "an-older-version" }, changed), /il video non lo contiene/);
});

test("a failed final check offers the partial file; other failures give the message and a way to try again", () => {
  const partialProject = (job: JobInfo): ProjectState => ({
    ...withJob(job, projectRendered),
    exports: [...projectRendered.exports, { name: "memories.partial", path: "projects/vacation-1b24e0c1/memories.partial.mp4", size: 1000, modified: "2026-11-16T10:04:00+00:00", partial: true }],
  });
  const checkFailed = failedJob("export", "check_failed", 3, "the duration does not match");
  const html = renderStarted(checkFailed, partialProject(checkFailed));
  const root = auditHtml(html, "export check failed");
  assert.match(html, /controllo finale del video è fallito/);
  assert.match(html, /the duration does not match/);
  const partial = all(root, (node) => node.tag === "a" && /Scarica il file parziale/.test(accessibleName(node, root)))[0]!;
  assert.equal(partial.attrs.href, "/api/projects/vacation-1b24e0c1/video/memories.partial?download=1");
  assert.ok(controlNames(root).includes("Esporta di nuovo"));

  const missing = failedJob("export", "missing_requirements", 4);
  const missingHtml = renderStarted(missing, withJob(missing, projectRendered));
  auditHtml(missingHtml, "export missing requirements");
  assert.match(missingHtml, /Manca qualcosa di necessario/);
  assert.doesNotMatch(missingHtml, /Scarica il file parziale/);

  const stopped = runningJob("export", { state: "interrupted", exit: { code: 143, key: "interrupted", message: "stopped", detail: null } });
  assert.match(renderStarted(stopped, withJob(stopped, projectRendered)), /Rilancialo per continuare/);
  const invalid = failedJob("export", "invalid_input", 2, "the plan has no elements");
  const invalidHtml = renderStarted(invalid, withJob(invalid, projectRendered));
  assert.match(invalidHtml, /le impostazioni o il piano non sono validi/i);
  assert.match(invalidHtml, /the plan has no elements/);
});

/** The dialog after it started `job`: the same component in the state it holds right then (its own id remembered). */
function renderStarted(job: JobInfo, project: ProjectState): string {
  return renderToStaticMarkup(<ExportDialog project={project} status={{ job, progress: null, busy: false }} output={{ width: 1920, height: 1080 }}
    onClose={noop} onChanged={noop} startedJob={job.id} />);
}

test("the summary offers the full preview when there is none and the update when it is outdated, and starts nothing while a job runs", () => {
  const none = auditHtml(render(detail(NO_SELECTION)), "summary without preview");
  assert.ok(controlNames(none).includes("Anteprima completa") && controlNames(none).includes("Esporta video"));
  const outdated = clone(projectPlanned);
  outdated.preview = { present: true, name: "memories_preview", modified: "2026-11-16T10:00:00+00:00", outdated: true };
  const html = render(detail(NO_SELECTION, { project: outdated }));
  const root = auditHtml(html, "summary outdated");
  assert.ok(controlNames(root).includes("Aggiorna l'anteprima"));
  assert.match(html, /non è aggiornata/);
  assert.match(html, /Non è in tempo reale/);
  const off = render(detail(NO_SELECTION, { project: outdated, render: { ...rendering, canStart: false } }));
  const offRoot = parseHtml(off);
  const update = all(offRoot, (node) => node.tag === "button" && accessibleName(node, offRoot) === "Aggiorna l'anteprima")[0]!;
  assert.ok("disabled" in update.attrs);
  const current = clone(outdated);
  current.preview.outdated = false;
  assert.match(render(detail(NO_SELECTION, { project: current })), /Anteprima aggiornata/);
});

test("the summary shows a running preview with its stop button, and the render warns about a save made after it started", () => {
  const job = runningJob("preview");
  const project = withJob(job);
  const html = render(detail(NO_SELECTION, { project, job: progressOf(job) }));
  const root = auditHtml(html, "summary with a preview running");
  assert.ok(controlNames(root).includes("Ferma"));
  assert.ok(!controlNames(root).includes("Anteprima completa"), "no second render while one runs");
  assert.match(html, /Anteprima in corso/);
  const stale = withJob(runningJob("preview", { plan_revision: "an-older-version" }));
  assert.match(render(detail(NO_SELECTION, { project: stale })), /usa la versione di prima/);
});

test("the summary lists the exports with their path and a download link, and tells why the last render failed", () => {
  const html = render(detail(NO_SELECTION, { project: projectRendered }));
  const root = auditHtml(html, "summary with exports");
  assert.match(html, /memories\.mp4 · /);
  assert.match(html, /Percorso: projects\/vacation-1b24e0c1\/memories\.mp4/);
  const link = all(root, (node) => node.tag === "a" && /Scarica memories\.mp4/.test(accessibleName(node, root)))[0]!;
  assert.equal(link.attrs.href, "/api/projects/vacation-1b24e0c1/video/memories?download=1");
  const failed = withJob(failedJob("preview", "missing_requirements", 4, "ffmpeg is missing"), projectRendered);
  const failedHtml = render(detail(NO_SELECTION, { project: failed }));
  auditHtml(failedHtml, "summary with a failed preview");
  assert.match(failedHtml, /L&#x27;ultima anteprima non è riuscita/);
  assert.match(failedHtml, /Manca qualcosa di necessario/);
  assert.match(failedHtml, /ffmpeg is missing/);
  const stopped = withJob(runningJob("preview", { state: "interrupted", exit: { code: 143, key: "interrupted", message: "stopped", detail: null } }), projectRendered);
  assert.doesNotMatch(render(detail(NO_SELECTION, { project: stopped })), /non è riuscita/, "a preview the user stopped is not a failure");
});

test("the settings form has the automatic preview option with its hint", () => {
  const html = render(<SettingsForm project={projectPlanned} mode="edit" onSaved={noop} onStarted={noop} ai={aiAvailable} tracks={[]} />);
  const root = auditHtml(html, "settings with the automatic preview");
  const box = all(root, (node) => node.tag === "input" && node.attrs.id === "s-auto-preview")[0]!;
  assert.equal(accessibleName(box, root), "Prepara l'anteprima dopo ogni nuovo piano");
  assert.ok("checked" in box.attrs, "on by default");
  assert.equal(box.attrs["aria-describedby"], "s-auto-preview-hint");
  const off = clone(projectPlanned);
  off.settings.auto_preview = false;
  const offRoot = parseHtml(render(<SettingsForm project={off} mode="edit" onSaved={noop} onStarted={noop} ai={aiAvailable} tracks={[]} />));
  assert.ok(!("checked" in all(offRoot, (node) => node.attrs.id === "s-auto-preview")[0]!.attrs));
});

// --- the sound of the clips (the "Video audio" lane) ---

/** The plan of the fixture with its first moment heard (seconds 1 to 5 of the clip, at 80%), on a video that has sound. */
function withSound(has: boolean | null = true) {
  const document = clone(planDocument);
  const clip = document.plan.elements.find((element) => element.type === "video")!;
  const from = clip.start ?? 0;
  clip.audio = { start: from + 1, end: from + 3, volume: 0.8, fade_in: 0.5, fade_out: 0, origin: "user" };
  const library = withPlan(clone(catalog), document.plan);
  for (const video of library.videos) video.has_audio = has;
  return { document, library, clip };
}

const soundTimeline = (selection: Selection, options: { actions?: typeof editable; has?: boolean; document?: typeof planDocument; known?: boolean } = {}) => {
  const { document, library } = withSound(options.has ?? true);
  return render(<Timeline projectId="p" document={options.document ?? document} catalog={library} sounds={options.known === false ? new Map() : sounds}
    waveforms={waveforms} selection={selection} playhead={0} actions={options.actions ?? editable} onSelect={noop} onSeek={noop} />);
};

const soundButtons = (root: HtmlNode) => all(root, (node) => node.tag === "button" && (node.attrs.class ?? "").startsWith("snd__body"));
const namesOf = (root: HtmlNode, role: string) => all(root, (node) => node.attrs.role === role).map((node) => accessibleName(node, root));

test("the sound lane has a named button under every video, which says whether the clip is heard", () => {
  const root = auditHtml(soundTimeline(NO_SELECTION), "sound lane");
  const videos = planDocument.plan.elements.filter((element) => element.type === "video").length;
  const names = soundButtons(root).map((button) => accessibleName(button, root));
  assert.equal(names.length, videos);
  assert.match(names[0]!, /^Audio della clip \d+: volume 80%$/);
  assert.ok(names.slice(1).every((name) => /disattivato$/.test(name)));
  assert.equal(all(root, (node) => node.attrs.role === "list" && node.attrs["aria-label"] === "Audio delle clip").length, 1);
});

test("a video without sound says so and cannot be selected", () => {
  const html = soundTimeline(NO_SELECTION, { has: false });
  const root = auditHtml(html, "sound lane without sound");
  assert.equal(soundButtons(root).length, 0);
  assert.match(html, /Senza audio/);
});

test("the sound of a clip stays selectable while its waveform is not there", () => {
  const root = auditHtml(soundTimeline(NO_SELECTION, { known: false }), "sound lane while loading");
  assert.ok(soundButtons(root).length > 0);
  assert.equal(all(root, (node) => (node.attrs.class ?? "") === "snd__heard").length, 1, "the heard stretch is drawn all the same");
});

test("a selected sound has two named handles for the edges of what is heard, unless the plan is read-only or the clip silent", () => {
  const { clip } = withSound();
  const selection: Selection = { kind: "sound", element: clip.id };
  const root = auditHtml(soundTimeline(selection), "selected sound");
  const handles = namesOf(root, "separator").filter((name) => name.includes("audio"));
  assert.deepEqual(handles, ["Inizio dell'audio", "Fine dell'audio"]);
  assert.equal(namesOf(parseHtml(soundTimeline(selection, { actions: readOnly })), "separator").filter((name) => name.includes("audio")).length, 0);
  const silent = clone(planDocument);
  assert.equal(namesOf(parseHtml(soundTimeline(selection, { document: silent })), "separator").filter((name) => name.includes("audio")).length, 0);
});

test("the Detail panel of a heard clip has the preview, the volume, both fades and the button that silences it", () => {
  const { document, library, clip } = withSound();
  const html = render(detail({ kind: "sound", element: clip.id }, { document, catalog: library }));
  const root = auditHtml(html, "sound detail");
  const sliders = all(root, (node) => node.tag === "input" && node.attrs.type === "range");
  assert.deepEqual(sliders.map((slider) => accessibleName(slider, root)), ["Volume", "Fade-in", "Fade-out"]);
  assert.deepEqual([sliders[0]!.attrs.min, sliders[0]!.attrs.max, sliders[0]!.attrs.step, sliders[0]!.attrs.value], ["0", "150", "10", "80"]);
  assert.deepEqual([sliders[1]!.attrs.max, sliders[2]!.attrs.max], ["2", "1.5"], "a fade goes as far as the other one leaves");
  assert.equal(all(root, (node) => node.tag === "video").length, 1);
  assert.ok(buttonNames(root).includes("Disattiva audio"));
  assert.match(html, /Audio della clip/);
  const locked = auditHtml(render(detail({ kind: "sound", element: clip.id }, { document, catalog: library, actions: readOnly })), "read-only sound");
  assert.equal(all(locked, (node) => node.tag === "input").length, 0);
});

test("the Detail panel of a silent clip offers to turn its sound on, and not on a video without sound", () => {
  const { library, clip } = withSound();
  const root = auditHtml(render(detail({ kind: "sound", element: clip.id }, { catalog: library })), "silent sound");
  assert.ok(buttonNames(root).includes("Attiva audio"));
  assert.equal(all(root, (node) => node.tag === "input").length, 0);
  const none = withSound(false);
  const html = render(detail({ kind: "sound", element: clip.id }, { catalog: none.library }));
  assert.ok(!buttonNames(parseHtml(html)).includes("Attiva audio"));
  assert.match(html, /Senza audio/);
});

test("a video whose sound cannot be read says so about the video, not about a music track", () => {
  const { document, library, clip } = withSound();
  const failed = new Map(library.videos.map((video) => [video.media, null] as const));
  const html = render(detail({ kind: "sound", element: clip.id }, { document, catalog: library, sounds: failed }));
  assert.match(html, /Non riesco a leggere l&#x27;audio di questo video\./);
  assert.doesNotMatch(html, /questo brano/);
});

test("the preview of a clip has a new address after a saved change, or the browser would play the one it already has", () => {
  const { document, library, clip } = withSound();
  const address = (saved: typeof planDocument, onScreen = saved): string => {
    const html = render(detail({ kind: "sound", element: clip.id }, { document: onScreen, savedPlan: saved.plan, catalog: library }));
    return all(parseHtml(html), (node) => node.tag === "video")[0]!.attrs.src!;
  };
  const louder = clone(document);
  louder.plan.elements.find((element) => element.id === clip.id)!.audio!.volume = 1.2;
  assert.notEqual(address(louder), address(document));
  assert.equal(address(clone(document)), address(document), "the same clip, the same address");
  assert.equal(address(document, louder), address(document), "an edit still to save keeps the address");
});


/** The fixture report with a problem of every kind the interface explains, so every text is rendered. */
function troubledReport() {
  const broken = report.files[0]!;
  const codes = ["metadata_unreadable", "sampling_failed", "no_candidates", "all_discarded", "all_duplicates", "ai_frame_failed", "ai_model_timeout", "ai_model_failed",
    "ai_skipped_budget", "ai_skipped_after_failures", "ai_unavailable", "ai_not_offered", "ai_aborted", "date_from_mtime", "analysis_stale", "not_recorded"];
  const severity = (code: string) => (code.includes("aborted") || code.includes("unreadable") || code === "sampling_failed" ? "error" : code === "not_recorded" || code === "ai_not_offered" || code === "all_duplicates" ? "info" : "warning");
  return {
    ...clone(report),
    ai: { used: true, coverage: { model: "m", mode: "time_budget", limit: 60, candidates: 9, selected: 9, analyzed: 4, from_cache: 1, failed: 2, skipped_by_budget: 3, skipped_after_failures: 0, aborted: false, seconds_per_frame: 31.5, placement: "gpu" }, outcomes: { analyzed: 4, model_failed: 2, skipped_budget: 3 } },
    problems: codes.map((code) => ({ code, severity: severity(code) as "error" | "warning" | "info", count: 2, files: [{ path: broken.path, media: broken.media, message: "ffprobe said no" }] })),
    files: [{ ...broken, readable: false, issue: { path: broken.path, code: "metadata_unreadable", message: "ffprobe said no" }, candidates: 0, eligible: 0 }, ...report.files.slice(1)],
  };
}

test("the report: sections have headings, the table has headers, every problem explains itself", () => {
  const html = render(<ReportView projectId={projectPlanned.id} report={troubledReport()} onOpenEditor={noop} />);
  const root = auditHtml(html, "report");
  assert.equal(all(root, (node) => node.tag === "h1").length, 1);
  assert.ok(all(root, (node) => node.tag === "h2").length >= 8);
  assert.ok(all(root, (node) => node.tag === "th" && node.attrs.scope === "col").length >= 6);
  assert.equal(all(root, (node) => node.tag === "li" && /problem--/.test(node.attrs.class ?? "")).length, 16);
  assert.equal((html.match(/Cosa è successo/g) ?? []).length, 16);
  assert.equal((html.match(/Cosa fare/g) ?? []).length, 16);
  assert.doesNotMatch(html, /report\.problem\./, "every code has its texts");
  assert.ok(all(root, (node) => node.attrs.role === "img").length >= 2, "the charts have a text for assistive technology");
});

test("a clean report says so, and an old one says what it does not know", () => {
  const clean = render(<ReportView projectId="p" report={{ ...clone(report), problems: [] }} onOpenEditor={noop} />);
  auditHtml(clean, "report (clean)");
  assert.match(clean, /Nessun problema/);
  const old = { ...clone(report), recorded: false, timing: { ...report.timing, recorded: false, total_seconds: null, phases: [] }, ai: { ...report.ai, outcomes: null } };
  const html = render(<ReportView projectId="p" report={old} onOpenEditor={noop} />);
  auditHtml(html, "report (old)");
  assert.match(html, /I tempi non sono stati registrati/);
  assert.match(html, /non registrato/);
});

const troubledProject = (): ProjectState => {
  const project = clone(projectPlanned);
  project.analysis.problems = [{ code: "ai_model_timeout", severity: "warning", count: 4 }, { code: "ai_skipped_budget", severity: "warning", count: 12 }];
  return project;
};

test("the report button warns, with the reasons, only when a new run may solve something", () => {
  const button = (project: ProjectState) => {
    const root = auditHtml(render(<TopBar project={project} catalog={catalog} requested={30} working={false} onChangeFolder={noop} onSettings={noop} onReport={noop} />), "top bar with the report");
    return all(root, (node) => node.tag === "button" && (node.attrs["aria-label"] ?? "").startsWith("Report analisi"))[0]!;
  };
  const calm = button(projectPlanned);
  assert.equal(calm.attrs["aria-label"], "Report analisi");
  assert.equal(calm.attrs.title, "Report analisi");
  assert.equal(all(calm, (node) => node.tag === "svg").length, 1);
  const warned = button(troubledProject());
  assert.equal(warned.attrs["aria-label"], "Report analisi: 2 tipi di problema da rivedere");
  assert.match(warned.attrs.title ?? "", /Il modello non ha risposto in tempo: 4\n• Fotogrammi fuori dal tempo dell(&#x27;|')IA: 12/);
  assert.equal(all(warned, (node) => node.tag === "svg").length, 2, "an icon, not only the colour");
});

test("the report button at the end of an analysis warns, with the reasons, only when a new run may solve something", () => {
  const button = (problems: ProjectState["analysis"]["problems"]) =>
    all(auditHtml(render(<ReportButton problems={problems} onReport={noop} />), "report button"), (node) => node.tag === "button")[0]!;
  const clean = button([]);
  assert.equal(all(clean, (node) => node.tag === "svg").length, 0);
  assert.equal(clean.attrs.title, undefined);
  const warned = button([{ code: "ai_model_timeout", severity: "warning", count: 4 }]);
  assert.equal(all(warned, (node) => node.tag === "svg").length, 1);
  assert.match(warned.attrs.title ?? "", /nuovo tentativo può risolvere:\n• .+: 4$/);
});

test("the report offers to complete the analysis, a new plan and the settings, and says when the last run got nothing", () => {
  const troubled = troubledReport();
  const box = (ai: typeof troubled.ai) => render(<ReportView projectId="p" report={troubled} onOpenEditor={noop}
    retry={<RetryAnalysis project={troubledProject()} ai={ai} onSettings={noop} onStarted={noop} />} />);
  const html = box(troubled.ai);
  const root = auditHtml(html, "report with the retry");
  assert.equal(all(root, (node) => node.tag === "button" && accessibleName(node, root) === "Completa l'analisi").length, 1);
  assert.equal(all(root, (node) => node.tag === "button" && accessibleName(node, root) === "Rigenera il piano…").length, 1);
  assert.equal(all(root, (node) => node.tag === "button" && accessibleName(node, root) === "Impostazioni").length, 1);
  assert.doesNotMatch(html, /Rigenerare il piano\?/, "the confirmation appears on the click");
  assert.doesNotMatch(html, /nessuna risposta nuova/);
  assert.doesNotMatch(html, /il piano è ancora quello di prima/);
  assert.match(box({ ...troubled.ai, coverage: { ...troubled.ai.coverage, from_cache: 4 } }), /nessuna risposta nuova/);
});

test("after an analysis completed on its own the report says the plan is the old one, even with no problems left", () => {
  const completed = (project: ProjectState): ProjectState => {
    project.job = { id: "j", type: "analysis", name: null, state: "done", started_at: "now", finished_at: "now", exit: null, plan_revision: null };
    return project;
  };
  const box = (project: ProjectState) => auditHtml(render(<RetryAnalysis project={project} ai={troubledReport().ai} onSettings={noop} onStarted={noop} />), "completed analysis");
  const names = (root: HtmlNode) => all(root, (node) => node.tag === "button").map((node) => accessibleName(node, root));
  assert.deepEqual(names(box(completed(clone(projectPlanned)))), ["Rigenera il piano…", "Impostazioni"], "nothing left to complete");
  assert.deepEqual(names(box(completed(troubledProject()))), ["Completa l'analisi", "Rigenera il piano…", "Impostazioni"]);
  assert.match(render(<RetryAnalysis project={completed(clone(projectPlanned))} ai={troubledReport().ai} onSettings={noop} onStarted={noop} />), /il piano è ancora quello di prima/);
});

test("the settings have the time for one frame, empty when the configuration decides", () => {
  const field = (change: (project: ProjectState) => void) => {
    const project = clone(projectPlanned);
    change(project);
    const root = auditHtml(render(<SettingsForm project={project} mode="edit" onSaved={noop} onStarted={noop} ai={aiAvailable} tracks={[]} />), "settings with the time for one frame");
    return all(root, (node) => node.attrs.id === "s-ai-timeout")[0]!;
  };
  assert.equal(field((project) => { project.settings.ai = null; }).attrs.value, "");
  assert.equal(field((project) => { project.settings.ai_timeout = 300; }).attrs.value, "300");
  assert.ok("disabled" in field((project) => { project.settings.ai = false; }).attrs);
});

test("the settings have the frames per video moment, empty when the configuration decides", () => {
  const field = (change: (project: ProjectState) => void) => {
    const project = clone(projectPlanned);
    change(project);
    const root = auditHtml(render(<SettingsForm project={project} mode="edit" onSaved={noop} onStarted={noop} ai={aiAvailable} tracks={[]} />), "settings with the frames per video moment");
    return all(root, (node) => node.attrs.id === "s-ai-samples")[0]!;
  };
  assert.equal(field((project) => { project.settings.ai = null; }).attrs.value, "");
  assert.equal(field((project) => { project.settings.ai_samples_per_segment = 3; }).attrs.value, "3");
  assert.ok("disabled" in field((project) => { project.settings.ai = false; }).attrs);
});

test("leaving the application asks first; without the launcher there is no button", () => {
  assert.equal(render(<ExitButton />), "");
  const root = auditHtml(render(<ExitDialog onConfirm={noop} onCancel={noop} />), "exit dialog");
  const dialog = all(root, (node) => node.tag === "dialog")[0]!;
  assert.equal(accessibleName(dialog, root), "Chiudere Vacation Memories?");
  assert.deepEqual(all(root, (node) => node.tag === "button").map((node) => accessibleName(node, root)), ["Esci", "Annulla"]);
});
