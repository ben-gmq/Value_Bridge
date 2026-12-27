import ELK from 'elkjs/lib/elk-api.js';

let elk = null;

export function elkLayout(graph) {
  if (!elk) {
    elk = new ELK({ workerFactory: () => new Worker(new URL('./elk.worker.js', import.meta.url), { type: 'module' }) });
  }
  return elk.layout(graph);
}

export const LAYERED_RIGHT = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.edgeRouting': 'ORTHOGONAL',
  'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
  'elk.spacing.nodeNode': '40',
  'elk.layered.spacing.nodeNodeBetweenLayers': '70',
};

export const LOW_ZOOM = 0.45;

const overlaps = (a, b, gap) => a.x < b.x + b.w + gap && b.x < a.x + a.w + gap
  && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

export function pushClear(boxes, gap = 24) {
  const placed = boxes.filter((b) => b.pinned).map((b) => ({ ...b }));
  const free = boxes.filter((b) => !b.pinned).map((b) => ({ ...b }))
    .sort((a, b) => a.y - b.y || a.x - b.x);
  for (const b of free) {
    for (let guard = 0; guard <= placed.length; guard += 1) {
      const hit = placed.find((p) => overlaps(b, p, gap));
      if (!hit) break;
      b.y = hit.y + hit.h + gap;
    }
    placed.push(b);
  }
  return new Map(placed.map((b) => [b.id, { x: b.x, y: b.y }]));
}
