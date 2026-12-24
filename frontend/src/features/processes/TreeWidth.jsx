import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import { Box, Tooltip } from '@mui/material';
import { t } from '../../i18n/t';

// L5-5: the function tree's width is the person's own choice, kept in this browser for every project.
const STORE_KEY = 'vb.chartTree.width';
const HANDLE = 16;                             // the handle stands in the gap between tree and right side
const TREE_MIN = 280;
const RIGHT_MIN = 520;
const STEP = 16;                               // one arrow key press

const clamp = (v, min, max) => Math.min(max, Math.max(min, v));

// `room` is the width both sides share. The standard width is always allowed, also where the right side then has
// less than RIGHT_MIN (a window just over 1100px).
function limits(room) {
  const standard = Math.round(clamp(room * 0.32, 340, 440));
  return { standard, min: TREE_MIN, max: Math.max(standard, Math.floor(room - HANDLE - RIGHT_MIN)) };
}

function readWidth() {
  try {
    const v = Number(window.localStorage.getItem(STORE_KEY));
    return Number.isFinite(v) && v > 0 ? v : null;
  } catch { return null; }
}

/** The grid that holds tree | handle | right side: spread `gridProps` on it and `handleProps` on TreeHandle. */
export function useTreeWidth(wide) {
  const gridRef = useRef(null);
  const [room, setRoom] = useState(0);
  const [chosen, setChosen] = useState(readWidth);         // null = the standard width
  useLayoutEffect(() => {
    const el = gridRef.current;
    if (!el) return undefined;
    const measure = () => setRoom(el.clientWidth);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const { standard, min, max } = limits(room);
  const width = clamp(chosen ?? standard, min, max);       // a smaller window narrows the tree; the choice is kept
  const choose = useCallback((v) => {
    setChosen(v);
    try {
      if (v == null) window.localStorage.removeItem(STORE_KEY); else window.localStorage.setItem(STORE_KEY, String(v));
    } catch { /* private window: this visit only */ }
  }, []);
  // While dragging only the grid's own variable moves, so a long tree is not drawn again at every pixel.
  const preview = useCallback((v) => gridRef.current?.style.setProperty('--tree-w', `${v}px`), []);

  return {
    gridProps: { ref: gridRef, style: wide ? { '--tree-w': `${width}px` } : undefined,
      sx: { display: 'grid', alignItems: 'start', columnGap: 0, rowGap: 2,
        gridTemplateColumns: wide ? `var(--tree-w) ${HANDLE}px minmax(0,1fr)` : 'minmax(0,1fr)' } },
    handleProps: { width, min, max, onPreview: preview, onChoose: choose },
  };
}

/** Drag, arrow keys (Home / End = narrowest / widest), double-click or Enter for the standard width. */
export function TreeHandle({ width, min, max, onPreview, onChoose, sx }) {
  const drag = useRef(null);                               // { x, from, to }
  const [dragging, setDragging] = useState(false);
  const end = () => {
    const d = drag.current;
    drag.current = null;
    setDragging(false);
    if (d && d.to !== d.from) onChoose(d.to);
  };
  const onKeyDown = (e) => {
    const to = { ArrowLeft: width - STEP, ArrowRight: width + STEP, Home: min, End: max }[e.key];
    if (to === undefined && e.key !== 'Enter') return;
    e.preventDefault();
    onChoose(to === undefined ? null : clamp(to, min, max));
  };
  return (
    <Tooltip title={dragging ? '' : t('processes.treeWidth.help')} enterDelay={600} followCursor>
      <Box role="separator" tabIndex={0} aria-orientation="vertical" aria-label={t('processes.treeWidth.label')}
        aria-valuenow={width} aria-valuemin={min} aria-valuemax={max}
        onMouseDown={(e) => e.preventDefault()}             // no text selection, and a field being typed in keeps its focus
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, from: width, to: width };
          setDragging(true);
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          d.to = Math.round(clamp(d.from + e.clientX - d.x, min, max));
          onPreview(d.to);
        }}
        onPointerUp={end} onLostPointerCapture={end}
        onDoubleClick={() => onChoose(null)} onKeyDown={onKeyDown}
        sx={(th) => ({ ...sx, cursor: 'col-resize', touchAction: 'none', outline: 'none', display: 'flex', alignItems: 'center',
          justifyContent: 'center',
          '&::before': { content: '""', width: 4, height: dragging ? '100%' : 48, borderRadius: '2px',
            bgcolor: dragging ? th.vars.palette.brand.ftcViolet : th.vars.palette.divider },
          '&:hover::before, &:focus-visible::before': { height: '100%', bgcolor: th.vars.palette.brand.ftcViolet } })} />
    </Tooltip>
  );
}
