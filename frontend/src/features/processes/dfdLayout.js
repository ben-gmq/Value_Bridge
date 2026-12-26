// Where the boxes and lines of a DFD stand (HR-4, HR-5; spec §4.1a). Pure functions: DfdPage draws the result.
//
// A lane is a grid: one column per rank, one row per process that shares a lane and a rank. What starts or feeds a
// process stands above it, what it makes stands below it, so a column is one box wide and every box is inside the
// lane of the process it deals with. Lines run only where no box stands: beside a column, or in the free strip at
// the foot of a row. Every box is as tall as its text.
//
// A long diagram is drawn in parts (HR-6), cut between two ranks where its content has the least to join (`cutRanks`):
// how many columns a part has depends on the diagram, not on a fixed number. Each trigger, store and party stands in one part, its home; a part whose steps use one that stands elsewhere shows a connector in its place, with
// the same letter. Parts, homes and letters are worked out from the graph each time; nothing about them is stored.
//
// A condition (CS-1) is a diamond right under the process that decides, with its question beside it. One line leaves it
// for each next process, with the answers that lead there. A next process in another part or diagram stands under the
// diamond as a connector naming it, and so does "Ends here"; the process it leads to shows a connector naming the one
// that decides. These boxes move with their process and save no place of their own.
import { MarkerType } from '@xyflow/react';

export const BOX_W = 210;
export const LABEL_W = 140;
export const TRIG = 40;                 // the start circle; its name stands beside it
export const MARK = 44;                 // the diamond; its question stands beside it
const GAP_X = 92;
const COL_W = BOX_W + GAP_X;
const FIRST_X = LABEL_W + 56;
const LANE_PAD = 24;
const EASY_COLS = 3;                    // the columns seen at once beside the details panel in a 1440 px window; a part may have more
const CHIP_H = 26;                      // a row of part chips in a box
const STACK_GAP = 36;                   // between boxes of one column; more where a line carries a label
const LINE_H = 19;
const LABEL_LINE = 14;
const LABEL_TEXT = { size: 11.5, weight: 500 };
const TRACK = 10;                       // between two lines in the free strip

export const stepNode = (id) => `s${id}`;
export const storeNode = (id) => `d${id}`;
export const partyNode = (id) => `x${id}`;
export const trigNode = (id) => `t${id}`;
export const decisionNode = (id) => `q${id}`;
/** The far end of a flow: its store, its party or its trigger. */
export const farNode = (f) => ({ STORE: storeNode(f.data_entity_id), EXTERNAL: partyNode(f.external_entity_id),
  TRIGGER: trigNode(f.process_trigger_id) }[f.kind]);
export const flowId = (f, i) => `f${i}-${f.kind}-${f.bfc_node_id}-${f.direction}`;

/** The stores to draw: one no line reaches (its data moves only with an outside party) is named on that party's line. */
export const drawnStores = (g) => {
  const used = new Set(g.flows.filter((f) => f.kind === 'STORE').map((f) => f.data_entity_id));
  return g.stores.filter((s) => used.has(s.data_entity_id));
};

const WORDS = /[\u3000-\u9fff\uf900-\ufaff\uff00-\uffef]|[^\s\u3000-\u9fff\uf900-\ufaff\uff00-\uffef]+\s*|\s+/g;
let ctx = null;
/** `text` broken into lines no wider than `width`, as the browser breaks it: at spaces, and between Japanese characters. */
function wrapText(text, width, { size, weight, family }) {
  ctx ??= document.createElement('canvas').getContext('2d');
  ctx.font = `${weight} ${size}px ${family}`;
  const fits = (s) => ctx.measureText(s).width <= width;
  const lines = [];
  let line = '';
  for (const part of String(text ?? '').match(WORDS) ?? []) {
    if (fits((line + part).trimEnd())) { line += part; continue; }
    if (line.trim()) lines.push(line.trimEnd());
    line = '';
    for (const ch of part.trimStart()) {       // a word longer than a line breaks inside itself
      if (line && !fits((line + ch).trimEnd())) { lines.push(line); line = ''; }
      line += ch;
    }
  }
  if (line.trim()) lines.push(line.trimEnd());
  return lines;
}

const byRank = (g) => [...g.processes].sort((a, b) => a.rank - b.rank || a.hier_code.localeCompare(b.hier_code));

/** Of the steps that use an object, the one it stands beside: the first that writes a store, else the first that uses it. */
function homeStep(steps, uses) {
  const writes = uses.filter((f) => f.kind === 'STORE' && f.direction === 'O');
  const ids = new Set((writes.length ? writes : uses).map((f) => f.bfc_node_id));
  return steps.find((p) => ids.has(p.bfc_node_id));
}

const letter = (i) => (i < 26 ? '' : letter(Math.floor(i / 26) - 1)) + String.fromCharCode(65 + (i % 26));

/**
 * Where a diagram of `ranks` columns is cut into parts: the first rank of each part. `spans` holds the first and last rank
 * of everything that joins steps: a store, party or trigger with those that use it, a case with where it leads. A cut
 * costs 1, and 1 more for each span it breaks, as the reader then follows a connector. A part costs 1, 3, 6, … for one, two,
 * three columns over EASY_COLS, which are reached by moving sideways, and 1 if it is a single column. The cheapest set of
 * cuts wins; of equals, the one with fewer parts. The window's size plays no part, so "Part 2" is the same for everyone.
 */
function cutRanks(ranks, spans) {
  const best = [{ cost: 0, starts: [] }];                          // best[n]: the first n columns
  for (let end = 1; end <= ranks; end += 1) {
    for (let from = 0; from < end; from += 1) {
      const over = Math.max(0, end - from - EASY_COLS);
      const cut = from ? 1 + spans.filter(([lo, hi]) => lo < from && hi >= from).length : 0;
      const cost = best[from].cost + cut + (over * (over + 1)) / 2 + (end - from === 1 && ranks > 1 ? 1 : 0);
      const starts = [...best[from].starts, from];
      const now = best[end];
      if (!now || cost < now.cost || (cost === now.cost && starts.length < now.starts.length)) best[end] = { cost, starts };
    }
  }
  return best[ranks].starts;
}

/**
 * The parts of a diagram: `count`, `from(part)` its first rank, `stepIn(part)` its first step, `partOf` every box's own
 * part (steps too), and `links`,
 * for each object used in more than one part, its letter and the parts that show a connector to it.
 */
export function splitParts(g) {
  const steps = byRank(g);
  const ranks = steps.length ? steps[steps.length - 1].rank + 1 : 1;
  const rankOf = new Map(steps.map((p) => [p.bfc_node_id, p.rank]));
  const uses = new Map();
  for (const f of g.flows) uses.set(farNode(f), [...(uses.get(farNode(f)) ?? []), f]);
  const joined = [...[...uses.values()].map((fs) => fs.map((f) => rankOf.get(f.bfc_node_id))),
    ...g.decisions.flatMap((d) => d.cases.filter((c) => rankOf.has(c.next_node?.bfc_node_id))
      .map((c) => [rankOf.get(d.bfc_node_id), rankOf.get(c.next_node.bfc_node_id)]))];
  const starts = cutRanks(ranks, joined.map((r) => [Math.min(...r), Math.max(...r)]));
  const count = starts.length;
  const from = (part) => starts[part];
  const stepPart = new Map(steps.map((p) => [p.bfc_node_id, starts.findLastIndex((first) => p.rank >= first)]));
  const partOf = new Map(steps.map((p) => [stepNode(p.bfc_node_id), stepPart.get(p.bfc_node_id)]));
  const shared = [];
  for (const [id, fs] of uses) {
    const home = stepPart.get(homeStep(steps, fs).bfc_node_id);
    partOf.set(id, home);
    const others = [...new Set(fs.map((f) => stepPart.get(f.bfc_node_id)))].filter((p) => p !== home).sort((a, b) => a - b);
    if (others.length) shared.push({ id, home, others });
  }
  shared.sort((a, b) => a.home - b.home || a.others[0] - b.others[0]);
  const stepIn = (part) => stepNode(steps.find((p) => stepPart.get(p.bfc_node_id) === part)?.bfc_node_id);
  return { count, from, stepIn, partOf, links: new Map(shared.map((s, i) => [s.id, { letter: letter(i), home: s.home, others: s.others }])) };
}

/** The size of each box, from its text; measured a little narrower than it is drawn, so an estimate never cuts a line. */
function sizeOf(type, data, family) {
  const lines = (text, w, size, weight) => Math.max(1, wrapText(text, w - 6, { size, weight, family }).length);
  if (type === 'step') {
    const systems = systemCodes(data.node);
    return { w: BOX_W, h: 43 + lines(data.node.node_name, BOX_W - 23, 15, 700) * LINE_H
      + (systems ? lines(systems, BOX_W - 23, 11.5, 400) * 16 : 0) };
  }
  if (type === 'connector') return { w: BOX_W, h: 42 + lines(data.name, BOX_W - 23, 13.5, 600) * 17 };
  if (type === 'decision') return { w: BOX_W, h: Math.max(MARK, lines(data.question, BOX_W - MARK - 8, 13.5, 600) * 17) };
  if (type === 'caseEnd') return { w: BOX_W, h: data.to ? 42 + lines(data.to.node_name, BOX_W - 23, 13.5, 600) * 17 : 26 };
  const chips = data.link ? Math.ceil((data.link.others.length + 1) / (type === 'trigger' ? 2 : 3)) * CHIP_H : 0;
  if (type === 'store') return { w: BOX_W, h: 35 + chips + lines(data.store.de_name, BOX_W - 36, 15, 600) * LINE_H };
  if (type === 'party') return { w: BOX_W, h: 35 + chips + lines(data.party.ext_name, BOX_W - 25, 15, 700) * LINE_H };
  return { w: BOX_W, h: Math.max(TRIG, chips + lines(data.trigger.trigger_name, BOX_W - TRIG - 8, 14.5, 700) * LINE_H) };
}
export const systemCodes = (node) => node.systems.map((a) => a.application_code).join(' · ');

/** A line's label, broken twice: for the space above or below a box, and for the narrow space between columns. */
function labelOf(text, family) {
  if (!text?.trim()) return null;
  const font = { ...LABEL_TEXT, family };
  const make = (width) => {
    const lines = text.split('\n').flatMap((l) => wrapText(l, width, font));
    return { lines, w: Math.max(...lines.map((l) => ctx.measureText(l).width)) + 16, h: lines.length * LABEL_LINE + 8 };
  };
  return { wide: make(BOX_W - 30), slim: make(74) };
}

/** The cases that lead to one place, together: [{ to, answers }], `to` null for "Ends here". */
function byTarget(cases) {
  const out = new Map();
  for (const c of cases) {
    const id = c.next_node?.bfc_node_id ?? null;
    if (!out.has(id)) out.set(id, { to: c.next_node, answers: [] });
    out.get(id).answers.push(c.case_label);
  }
  return [...out.values()];
}

/**
 * One part of the graph (`parts` from splitParts) → React Flow nodes and edges. A saved position (D-30) is kept only where the box fits inside its own lane
 * (HR-4); any other box takes its place in the layout, and the saved row is left as it is. `laneData(lane)` gives a
 * lane's words and `gapOf` each step's gaps. Line colours come later (`styleEdges`), so selecting a box rebuilds nothing.
 */
export function buildLayout(g, { parts, part, showOrder, gapOf, laneData, family }) {
  const steps = byRank(g).filter((p) => parts.partOf.get(stepNode(p.bfc_node_id)) === part);
  const first = parts.from(part);
  const box = (id, type, data, object) => ({ id, type, data: { ...data, object }, size: sizeOf(type, data, family) });
  const cells = new Map(steps.map((p) => [stepNode(p.bfc_node_id), { col: p.rank - first, lane: p.lane_key, above: [], below: [],
    step: box(stepNode(p.bfc_node_id), 'step', { node: p, gap: gapOf.get(p.bfc_node_id) },
      { object_type: 'STEP', object_id: p.bfc_node_id }) }]));

  // Each trigger, store and party stands beside one process (homeStep); so does the connector to one of another part.
  const flows = g.flows.map((f, i) => ({ f, id: flowId(f, i), far: farNode(f), step: stepNode(f.bfc_node_id) }))
    .filter((x) => cells.has(x.step))
    .map((x) => ({ ...x, label: x.f.kind === 'EXTERNAL' ? labelOf(x.f.label, family) : null }));
  const homeOf = new Map();
  const place = (id, type, data, object, words) => {
    const mine = flows.filter((x) => x.far === id);
    if (!mine.length) return;
    const link = parts.links.get(id);
    const b = parts.partOf.get(id) === part ? box(id, type, { ...data, link }, object)
      : { ...box(id, 'connector', { ...words, kind: type, link }), draggable: false };     // no `object`: its place is not saved
    const home = stepNode(homeStep(steps, mine.map((x) => x.f)).bfc_node_id);
    homeOf.set(id, home);
    const near = mine.filter((x) => x.step === home);
    // The labels of its lines to that process stand one under the other in the space between the two boxes.
    let y = 10;
    for (const x of near) if (x.label) { x.labelY = y; y += x.label.wide.h + 4; }
    b.gap = Math.max(STACK_GAP, y + 16);
    for (const x of near) x.gap = b.gap;
    const feeds = near.some((x) => x.f.direction === 'I') && !(type === 'store' && near.some((x) => x.f.direction === 'O'));
    cells.get(home)[feeds ? 'above' : 'below'].push(b);
  };
  // Conditions first, so they stand next to their process: the diamond and its ends below, what leads in from a process
  // that is not in this part above.
  const caseEdges = [];
  const attach = (step, side, id, type, data, label) => {
    const b = { ...box(id, type, { ...data, follows: step }), draggable: false, gap: label ? Math.max(STACK_GAP, label.wide.h + 26) : 24 };
    homeOf.set(id, step);
    cells.get(step)[side].push(b);
    return b.gap;
  };
  const caseEdge = (source, target, data) => caseEdges.push({ id: `c-${source}-${target}`, source, target, selectable: false, focusable: false,
    data: { ...data, isCase: true } });
  const answers = (list) => labelOf(list.join('\n'), family);
  const elsewhere = (ref) => ({ to: ref, part: parts.partOf.get(stepNode(ref.bfc_node_id)) });      // no part: another diagram
  const entering = new Map();
  const enter = (from, to, answer) => {
    const key = `a${from.bfc_node_id}-${to}`;
    if (!entering.has(key)) entering.set(key, { from, to: stepNode(to), list: [] });
    entering.get(key).list.push(answer);
  };
  const stepOf = new Map(g.processes.map((p) => [p.bfc_node_id, p]));
  for (const d of g.decisions) {
    const step = stepNode(d.bfc_node_id);
    if (!cells.has(step)) {
      for (const c of d.cases) if (c.next_node && cells.has(stepNode(c.next_node.bfc_node_id))) enter(stepOf.get(d.bfc_node_id), c.next_node.bfc_node_id, c.case_label);
      continue;
    }
    const q = decisionNode(d.bfc_node_id);
    attach(step, 'below', q, 'decision', { question: d.question });
    caseEdge(step, q, { route: 'ask', owner: step });
    let first = true;
    for (const { to, answers: list } of byTarget(d.cases)) {
      const label = answers(list);
      if (to && cells.has(stepNode(to.bfc_node_id))) { caseEdge(q, stepNode(to.bfc_node_id), { route: 'go', label, owner: step }); continue; }
      const id = `e${d.bfc_node_id}-${to?.bfc_node_id ?? 'end'}`;
      const gapH = attach(step, 'below', id, 'caseEnd', to ? elsewhere(to) : { to: null }, label);
      caseEdge(q, id, { route: first ? 'down' : 'side', label, gapH, stepEnd: 'source', home: true, owner: step });
      first = false;
    }
  }
  for (const a of g.arrivals) if (cells.has(stepNode(a.to_bfc_node_id))) enter(a.from_node, a.to_bfc_node_id, a.case_label);
  for (const [id, { from, to, list }] of entering) {
    const label = answers(list);
    const gapH = attach(to, 'above', id, 'caseEnd', { ...elsewhere(from), arriving: true }, label);
    caseEdge(id, to, { route: 'come', label, gapH, stepEnd: 'target', home: true, owner: to });
  }
  // Placed from the process outwards: a party stands next to it, a trigger farthest above.
  for (const x of g.externals) {
    place(partyNode(x.external_entity_id), 'party', { party: x }, { object_type: 'EXTERNAL', object_id: x.external_entity_id },
      { name: x.ext_name, code: x.ext_number });
  }
  for (const s of drawnStores(g)) {
    place(storeNode(s.data_entity_id), 'store', { store: s, crossArea: g.cross_area.includes(s.data_entity_id) },
      { object_type: 'ENTITY', object_id: s.data_entity_id }, { name: s.de_name, code: s.de_number });
  }
  for (const x of g.triggers) {
    place(trigNode(x.process_trigger_id), 'trigger', { trigger: x }, { object_type: 'TRIGGER', object_id: x.process_trigger_id },
      { name: x.trigger_name });
  }

  // Rows: the second process of one lane and rank stands under the first.
  const drawnLanes = g.lanes.filter((l) => steps.some((p) => p.lane_key === l.lane_key));
  const rows = new Map(drawnLanes.map((l) => [l.lane_key, []]));
  for (const c of cells.values()) {
    const list = rows.get(c.lane);
    let r = list.findIndex((row) => !row.cells.some((o) => o.col === c.col));
    if (r < 0) r = list.push({ cells: [], strips: new Map() }) - 1;
    list[r].cells.push(c);
    c.row = list[r];
  }

  // A line that cannot go straight to its own process or the next column runs in the strip at the foot of its row.
  const cellOf = (id) => cells.get(id) ?? cells.get(homeOf.get(id));
  const edges = flows.map((x) => {
    const into = x.f.direction === 'I';
    return { id: x.id, source: into ? x.far : x.step, target: into ? x.step : x.far,
      data: { flow: x.f, label: x.label, labelY: x.labelY, gapH: x.gap, home: homeOf.get(x.far) === x.step,
        stepEnd: into ? 'target' : 'source' } };
  });
  if (showOrder) {
    // The derived order (D-38), dashed: never stored, drawn on request, never removable (DR13-P3). Only between steps of
    // one part: from part to part the connectors carry the data the order comes from.
    g.order.forEach((o, i) => cells.has(stepNode(o.from_bfc_node_id)) && cells.has(stepNode(o.to_bfc_node_id)) && edges.push({ id: `o${i}`, source: stepNode(o.from_bfc_node_id), target: stepNode(o.to_bfc_node_id),
      data: { order: true }, selectable: false, focusable: false }));
  }
  edges.push(...caseEdges);
  const sources = [];
  const strips = new Map();
  for (const e of edges) {
    const from = cellOf(e.source);
    const key = e.data.order ? `o${e.source}` : e.source;
    if (!sources.includes(key)) sources.push(key);
    e.data.track = (sources.indexOf(key) % 3) * 7;
    if (e.data.home || e.data.route === 'ask' || cellOf(e.target).col === from.col + 1) continue;
    const strip = e.data.label ? e.id : key;
    if (!from.row.strips.has(strip)) from.row.strips.set(strip, { h: e.data.label ? e.data.label.wide.h + 6 : TRACK });
    strips.set(e.id, from.row.strips.get(strip));
  }

  // Heights first, then places.
  const nodes = [];
  const lanes = [];
  const laneOf = new Map();
  const width = FIRST_X + Math.max(0, ...steps.map((p) => p.rank - first)) * COL_W + BOX_W + 56;
  const stack = (list) => list.reduce((h, b) => h + b.size.h + b.gap, 0);
  let top = 0;
  for (const lane of drawnLanes) {
    let y = top + LANE_PAD;
    for (const row of rows.get(lane.lane_key)) {
      const stepTop = y + Math.max(...row.cells.map((c) => stack(c.above)));
      const stepH = Math.max(...row.cells.map((c) => c.step.size.h));
      for (const c of row.cells) {
        const x = FIRST_X + c.col * COL_W;
        const put = (b, at) => { nodes.push({ ...b, position: { x, y: at } }); laneOf.set(b.id, lane.lane_key); };
        c.step.size.h = stepH;                   // one row of processes, one height
        put(c.step, stepTop);
        let at = stepTop;
        for (const b of c.above) { at -= b.gap + b.size.h; put(b, at); }
        at = stepTop + stepH;
        for (const b of c.below) { put(b, at + b.gap); at += b.gap + b.size.h; }
      }
      y = stepTop + stepH + Math.max(...row.cells.map((c) => stack(c.below))) + 20;
      for (const s of row.strips.values()) { s.y = y + s.h / 2; y += s.h; }
      y += 12;
    }
    const height = Math.max(96, y - top);
    lanes.push({ lane, top, height });
    top += height;
  }
  for (const e of edges) e.data.stripY = strips.get(e.id)?.y;

  // Saved places, where they still fit; a box in the way of one moves right, inside its lane.
  const saved = new Map(g.layout.map((p) => [`${p.object_type}:${p.object_id}`, p]));
  const band = new Map(lanes.map((l) => [l.lane.lane_key, l]));
  const kept = [];
  const free = [];
  const moved = new Map();                                       // how far a process stands from its place in the layout
  for (const n of nodes) {
    const p = n.data.object && saved.get(`${n.data.object.object_type}:${n.data.object.object_id}`);
    const l = band.get(laneOf.get(n.id));
    const fits = p && p.x >= LABEL_W && p.x + n.size.w <= width && p.y >= l.top && p.y + n.size.h <= l.top + l.height;
    if (fits) {
      moved.set(n.id, { x: p.x - n.position.x, y: p.y - n.position.y });
      n.position = { x: p.x, y: p.y }; kept.push(n);
    } else free.push(n);
  }
  for (const n of free) {
    const by = moved.get(n.data.follows);
    const l = by && band.get(laneOf.get(n.id));
    if (by) {
      n.position = { x: Math.max(LABEL_W, n.position.x + by.x),
        y: Math.min(Math.max(l.top, n.position.y + by.y), l.top + l.height - n.size.h) };
    }
  }
  if (kept.length) {
    const hits = (a, b) => a.position.x < b.position.x + b.size.w + 16 && b.position.x < a.position.x + a.size.w + 16
      && a.position.y < b.position.y + b.size.h + 12 && b.position.y < a.position.y + a.size.h + 12;
    const placed = [...kept];
    for (const n of free.sort((a, b) => a.position.x - b.position.x || a.position.y - b.position.y)) {
      for (let hit = placed.find((b) => hits(n, b)); hit; hit = placed.find((b) => hits(n, b))) {
        n.position = { ...n.position, x: hit.position.x + hit.size.w + 24 };
      }
      placed.push(n);
    }
  }
  const right = Math.max(width, ...nodes.map((n) => n.position.x + n.size.w + 24));
  const drawn = nodes.map(({ size, ...n }) => {
    const l = band.get(laneOf.get(n.id));
    return { ...n, data: { ...n.data, size }, extent: [[LABEL_W, l.top], [right, l.top + l.height]] };   // a drag stays in its lane
  });
  return {
    nodes: [...lanes.map(({ lane, top: y, height }, i) => ({ id: `lane-${lane.lane_key}`, type: 'lane', position: { x: 0, y },
      draggable: false, selectable: false, connectable: false, focusable: false, zIndex: -1,
      data: { ...laneData(lane), width: right, height, shade: i % 2 === 1 } })), ...drawn],
    edges: markClear(edges.map((e) => ({ ...e, type: 'dfd', sourceHandle: 's-R', targetHandle: 't-L',
      interactionWidth: e.data.order ? 8 : 16 })), drawn),
  };
}

function rectOf(n) {
  const w = n.measured?.width ?? n.data.size.w;
  const h = n.measured?.height ?? n.data.size.h;
  const { x, y } = n.internals?.positionAbsolute ?? n.position;
  // `mx`: the middle of the mark at the box's right, the diamond or the end circle, whose size is `m`
  const m = n.type === 'decision' ? MARK : n.type === 'caseEnd' && !n.data.to ? 26 : 0;
  return { x, y, w, h, r: x + w, b: y + h, cx: x + w / 2, type: n.type, m, mx: x + w - MARK / 2 };
}
const sameColumn = (a, b) => Math.abs(a.cx - b.cx) < BOX_W / 2;

/** Marks each line whose two boxes stand one above the other with nothing between them: it may go straight. */
export function markClear(edges, nodes) {
  const rects = new Map(nodes.filter((n) => n.type !== 'lane').map((n) => [n.id, rectOf(n)]));
  return edges.map((e) => {
    const a = rects.get(e.source);
    const b = rects.get(e.target);
    if (!a || !b) return e;
    const [up, down] = a.y < b.y ? [a, b] : [b, a];
    const clear = sameColumn(a, b) && ![...rects].some(([id, o]) => id !== e.source && id !== e.target
      && o.x < up.cx + 8 && o.r > up.cx - 8 && o.y < down.y && o.b > up.b);
    return e.data.clear === clear ? e : { ...e, data: { ...e.data, clear } };
  });
}

/** The lines of a condition that keep to their column: process → diamond, and diamond → what stands under it. */
function routeCase(a, b, data, slotY) {
  const { label, route } = data;
  if (route === 'ask') {
    const x = Math.min(Math.max(b.mx, a.x + 12), a.r - 12);
    const y = Math.max(a.b, b.y - 12);
    return b.y >= a.b ? { points: [[x, a.b], [x, y], [b.mx, y], [b.mx, b.y]] }
      : { points: [[a.r, a.y + a.h / 2], [Math.max(a.r, b.r) + 12, a.y + a.h / 2], [Math.max(a.r, b.r) + 12, b.y + MARK / 2], [b.r, b.y + MARK / 2]] };
  }
  const foot = a.y + MARK;
  if (route === 'down' && Math.abs(a.mx - b.mx) < 1 && b.y > foot) {
    return { points: [[a.mx, foot], [a.mx, b.y]], label: label && { ...label.wide, x: Math.min(a.mx, a.r + 4 - label.wide.w / 2), y: slotY } };
  }
  const x = Math.max(a.r, b.r) + 12;
  const inX = b.m ? b.mx + b.m / 2 : b.r;
  const inY = b.y + (b.m || b.h) / 2;
  return { points: [[a.r, a.y + MARK / 2], [x, a.y + MARK / 2], [x, inY], [inX, inY]],
    label: label && { ...label.wide, x: x + 6 - label.wide.w / 2, y: slotY } };
}

/** The corners of one line between two boxes as they stand now, and where its label goes. `room`: how far before a box's
 * left side the line stops, so its arrow is not under the dot an editor draws from. */
export function routeLine(source, target, data, room = 0) {
  const a = rectOf(source);
  const b = rectOf(target);
  const { label, track } = data;
  const at = (r, part) => r.y + r.h * part;
  const inY = at(b, data.route === 'go' ? 0.2 : 0.5);          // a case comes in above the data
  // The labels between a process and a box that belongs to it stand in the space on the box's near side.
  const [step, far] = data.stepEnd === 'source' ? [a, b] : [b, a];
  const slotY = label && (far.y < step.y ? far.b : far.y - (data.gapH ?? 0)) + (data.labelY ?? 10) + label.wide.h / 2;
  if (['ask', 'down', 'side'].includes(data.route)) return routeCase(a, b, data, slotY);
  if (sameColumn(a, b) && data.route !== 'go') {
    if (b.y > a.b && data.clear) {                                  // straight down
      const x = a.type === 'trigger' ? a.x + TRIG / 2 : a.cx;
      const tx = x > b.x + 12 && x < b.r - 12 ? x : b.cx;
      const mid = (a.b + b.y) / 2;
      return { points: [[x, a.b], [x, mid], [tx, mid], [tx, b.y]],
        label: label && { ...label.wide, x, y: data.home ? slotY : mid } };
    }
    if (data.home && b.y > a.b) {                                   // down past another box: round the left side
      const x = Math.min(a.x, b.x) - 18;
      const outY = at(a, a.type === 'step' ? 0.8 : 0.5);
      return { points: [[a.x, outY], [x, outY], [x, inY], [b.x - room, inY]],
        label: label && { ...label.wide, x: x - 8 + label.wide.w / 2, y: slotY } };
    }
    if (data.home && a.y > b.b) {                                   // back up: round the right side
      const x = Math.max(a.r, b.r) + 18;
      return { points: [[a.r, at(a, 0.3)], [x, at(a, 0.3)], [x, at(b, 0.75)], [b.r + 2, at(b, 0.75)]],
        label: label && { ...label.wide, x: x + 8 - label.wide.w / 2, y: slotY } };
    }
  }
  const outY = a.type === 'decision' ? a.y + MARK / 2 : at(a, 0.5);
  const gap = b.x - a.r;
  if (gap >= 40 && gap < GAP_X * 1.6) {                             // the next column
    const x = Math.max(a.r + 12, b.x - 30 - track);
    return { points: [[a.r, outY], [x, outY], [x, inY], [b.x - room, inY]], label: label && { ...label.slim, x, y: (outY + inY) / 2 } };
  }
  const x1 = a.r + 30 + track;                                      // farther, or back: along the free strip
  const x2 = b.x - 30 - track;
  const y = data.stripY ?? Math.max(a.b, b.b) + 20;
  const [lo, hi] = [Math.min(x1, x2), Math.max(x1, x2)];
  const spot = [step.cx, step.cx - COL_W, step.cx + COL_W].find((x) => x > lo + 40 && x < hi - 40) ?? (lo + hi) / 2;
  return { points: [[a.r, outY], [x1, outY], [x1, y], [x2, y], [x2, inY], [b.x - room, inY]], label: label && { ...label.wide, x: spot, y } };
}

/** Corners → an SVG path with rounded turns. */
export function roundedPath(points, radius = 6) {
  const p = points.filter(([x, y], i) => i === 0 || Math.abs(x - points[i - 1][0]) + Math.abs(y - points[i - 1][1]) > 0.5);
  let d = `M${p[0].join(',')}`;
  for (let i = 1; i < p.length - 1; i += 1) {
    const [x, y] = p[i];
    const towards = ([ox, oy]) => {
      const len = Math.hypot(ox - x, oy - y);
      const r = Math.min(radius, len / 2);
      return `${x + ((ox - x) / len) * r},${y + ((oy - y) / len) * r}`;
    };
    d += ` L${towards(p[i - 1])} Q${x},${y} ${towards(p[i + 1])}`;
  }
  return `${d} L${p[p.length - 1].join(',')}`;
}

/** Lines in the shared look (canvas/edges.edgeLook); those touching the selected box in violet, over the others. */
export function styleEdges(edges, palette, sel, edgeLook) {
  return edges.map((e) => {
    if (e.data.order) {
      return { ...e, markerEnd: { type: MarkerType.ArrowClosed, color: palette.primary.main },
        style: { stroke: palette.primary.main, strokeWidth: 1.25, strokeDasharray: '6 4', opacity: 0.8 } };
    }
    const hot = sel != null && (e.source === sel || e.target === sel || e.data.owner === sel);
    const { markerColor, ...look } = edgeLook(palette, hot);
    if (e.data.isCase && !hot) {                                    // the way on, apart from the data lines
      return { ...e, ...look, zIndex: 0, style: { stroke: palette.brand.level4, strokeWidth: 2 },
        labelStyle: { ...look.labelStyle, fill: palette.text.primary, fontWeight: 600 }, labelBgStyle: { ...look.labelBgStyle, stroke: palette.brand.level4 },
        markerEnd: { type: MarkerType.ArrowClosed, color: palette.brand.level4 } };
    }
    return { ...e, ...look, zIndex: hot ? 1 : 0, markerEnd: { type: MarkerType.ArrowClosed, color: markerColor } };
  });
}
