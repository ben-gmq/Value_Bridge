import { Fragment, useMemo, useState } from 'react';
import { useQueries, useQuery } from '@tanstack/react-query';
import { Alert, Box, Button, Checkbox, Link, ListItemText, Menu, MenuItem, Table, TableBody, TableCell, TableHead, TableRow,
  Typography } from '@mui/material';
import ViewColumnOutlined from '@mui/icons-material/ViewColumnOutlined';
import { errorText } from '../../api/client';
import { appApi, dfdApi, orgApi } from '../../api/scope';
import { keys } from '../../app/links';
import { Card, Code, HierCode, LevelBadge, Segmented, Tag } from '../../components/kit';
import { MONO } from '../../theme/theme';
import { t } from '../../i18n/t';
import { DfdLight } from './DfdLight';
import { performerName } from './StepDfd';

// UF-1: the right side of the function chart is a table of what sits directly below the chosen function — one level at
// a time, never every process at once — or, on request, every process below it. A process opens its panel.

const byCode = (a, b) => a.hier_code.localeCompare(b.hier_code, undefined, { numeric: true });
const NEXT_SHOWN = 3;          // a cell names the nearest few; the process's own panel lists them all

/**
 * Process id → { ins, outs, next }: its input and output entity names and the processes that read what it writes, from
 * the DFD graph of every live top box of the chart (one read per box; nothing is stored). `next` follows the same
 * rule as the panel's "Leads to" (HowItRuns.useNeighbours): the readers in the graph, and those outside it.
 */
export function useChartIo(projectId, rows, enabled) {
  const roots = useMemo(() => rows.filter((r) => r.parent_bfc_node_id == null && r.is_active && !r.is_process), [rows]);
  const qs = useQueries({ queries: roots.map((r) => ({ queryKey: keys.dfdGraph(projectId, r.bfc_node_id),
    queryFn: () => dfdApi.graph(r.bfc_node_id), enabled })) });
  const stamp = qs.map((q) => q.dataUpdatedAt).join(',');
  const io = useMemo(() => {
    const out = new Map();
    for (const q of qs) {
      const g = q.data;
      if (!g) continue;
      const name = new Map(g.stores.map((s) => [s.data_entity_id, s.de_name]));
      const procs = new Map(g.processes.map((p) => [p.bfc_node_id, p]));
      // every flow that carries an entity: one exchanged with an outside party is drawn EXTERNAL, yet is step I/O too
      const store = g.flows.filter((f) => f.data_entity_id != null);
      const readers = new Map();
      const reads = (de, ref) => { if (ref) readers.set(de, [...(readers.get(de) ?? []), ref]); };
      store.filter((f) => f.direction === 'I').forEach((f) => reads(f.data_entity_id, procs.get(f.bfc_node_id)));
      (g.boundary?.out ?? []).forEach((b) => reads(b.data_entity_id, b));
      for (const f of store) {
        const e = out.get(f.bfc_node_id) ?? { ins: [], outs: [], next: [] };
        const side = f.direction === 'I' ? e.ins : e.outs;
        const n = name.get(f.data_entity_id) ?? `#${f.data_entity_id}`;
        if (!side.includes(n)) side.push(n);
        if (f.direction === 'O') {
          for (const r of readers.get(f.data_entity_id) ?? []) {
            if (r.bfc_node_id !== f.bfc_node_id && !e.next.some((x) => x.bfc_node_id === r.bfc_node_id)) e.next.push(r);
          }
          // the ones after this process in the chart come first, then the earlier ones
          const own = procs.get(f.bfc_node_id);
          const back = (x) => (own && byCode(x, own) < 0 ? 1 : 0);
          e.next.sort((a, b) => back(a) - back(b) || byCode(a, b));
        }
        out.set(f.bfc_node_id, e);
      }
    }
    return out;
  }, [stamp]); // eslint-disable-line react-hooks/exhaustive-deps -- `qs` is a new array every render; the stamp tracks its data
  return { io, loading: enabled && qs.some((q) => q.isLoading), error: qs.find((q) => q.error)?.error ?? null };
}

const COLUMNS = ['input', 'output', 'next', 'performer'];
const COL_MIN = { input: 110, output: 110, next: 135, performer: 115 };      // px, padding included
const STORE_KEY = 'vb.chartTable.hidden';      // this browser only: which columns the person took away

function readHidden() {
  try {
    const v = JSON.parse(window.localStorage.getItem(STORE_KEY) ?? '[]');
    return new Set(Array.isArray(v) ? v.filter((c) => COLUMNS.includes(c)) : []);
  } catch { return new Set(); }
}

function useColumns() {
  const [hidden, setHidden] = useState(readHidden);
  const toggle = (c) => {
    const n = new Set(hidden);
    if (!n.delete(c)) n.add(c);
    setHidden(n);
    try { window.localStorage.setItem(STORE_KEY, JSON.stringify([...n])); } catch { /* private window: this visit only */ }
  };
  return { hidden, toggle };
}

const Lines = ({ items, empty = '—' }) => (items.length
  ? items.map((x) => <Box key={x} component="span" sx={{ display: 'block' }}>{x}</Box>)
  : <Box component="span" sx={{ color: 'text.disabled' }}>{empty}</Box>);

/**
 * `rows` is the chart as the tree shows it (its filters applied), `scope` the function whose level is on show (null =
 * the top level), `io` from useChartIo. `counts` = processes and not-ready processes below each function.
 */
export function FunctionTable({ projectId, rows, scope, selectedId, mode, onMode, io, ioLoading, ioError, dfdOn, counts,
  emptyText, onOpen, onDetails, sx }) {
  const [menuAt, setMenuAt] = useState(null);
  const { hidden, toggle } = useColumns();
  const units = useQuery({ queryKey: keys.units(projectId), queryFn: () => orgApi.units(projectId) });
  const roles = useQuery({ queryKey: keys.roles(projectId), queryFn: () => orgApi.roles(projectId) });
  const apps = useQuery({ queryKey: keys.applications(projectId), queryFn: () => appApi.list(projectId) });
  const byId = useMemo(() => new Map(rows.map((r) => [r.bfc_node_id, r])), [rows]);
  const scopeId = scope?.bfc_node_id ?? null;
  const list = useMemo(() => {
    if (mode === 'level') {
      // a box whose parent is not on show (retired) stands at the top, as in the tree
      return rows.filter((r) => (scopeId == null ? !byId.has(r.parent_bfc_node_id) : r.parent_bfc_node_id === scopeId));
    }
    const under = (r) => { for (let p = r; p; p = byId.get(p.parent_bfc_node_id)) if (p.parent_bfc_node_id === scopeId) return true; return false; };
    return rows.filter((r) => r.is_process && (scopeId == null || under(r)));
  }, [rows, byId, scopeId, mode]);

  const anyProcess = list.some((r) => r.is_process);
  const anyFunction = list.some((r) => !r.is_process);
  const offered = COLUMNS.filter((c) => dfdOn || c === 'performer');      // data comes from the chart's DFD component
  const cols = anyProcess ? offered.filter((c) => !hidden.has(c)) : [];
  // L5-5: where the columns do not fit (a wide tree, a small window) they stand under the name as labelled lines, so
  // the table never scrolls sideways.
  const roomFor = 200 + (anyFunction ? 110 : 0) + cols.reduce((n, c) => n + COL_MIN[c], 0) + (dfdOn ? (anyFunction ? 130 : 70) : 0);
  const asLines = `@container (max-width: ${roomFor - 1}px)`;
  const cell = (r, c) => {
    if (!r.is_process) return null;
    const e = io.get(r.bfc_node_id);
    if (c === 'performer') return <Lines items={[performerName(r, units.data, roles.data, apps.data)].filter(Boolean)} />;
    if (ioLoading && !e) return <Box component="span" sx={{ color: 'text.disabled' }}>…</Box>;
    if (c === 'input') return <Lines items={e?.ins ?? []} />;
    if (c === 'output') return <Lines items={e?.outs ?? []} />;
    return e?.next.length ? <>{e.next.slice(0, NEXT_SHOWN).map((n) => (
      <Link key={n.bfc_node_id} component="button" type="button" underline="hover" color="inherit"
        onClick={(ev) => { ev.stopPropagation(); onOpen(n.bfc_node_id); }}
        sx={{ display: 'block', textAlign: 'left', font: 'inherit' }}>
        <Code tone="muted" sx={{ fontSize: 12, mr: 0.25 }}>{n.hier_code}</Code>{' '}{n.node_name}</Link>))}
      {e.next.length > NEXT_SHOWN && <Box component="span" sx={{ color: 'text.secondary' }}>{t('processes.run.more', { n: e.next.length - NEXT_SHOWN })}</Box>}</>
      : <Lines items={[]} />;
  };

  return (
    <Card title={scope ? <><HierCode sx={{ mr: 1 }}>{scope.hier_code}</HierCode>{scope.node_name}</> : t('processes.table.top')}
      sx={sx} bodySx={{ px: 0, pb: 0, gap: 0, minHeight: 0, overflow: 'auto' }}
      action={(
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
          <Segmented size="sm" label={t('processes.table.mode')} value={mode} onChange={onMode}
            options={['level', 'all'].map((v) => ({ value: v, label: t(`processes.table.mode.${v}`) }))} />
          <Button size="small" variant="outlined" startIcon={<ViewColumnOutlined />} aria-haspopup="menu"
            onClick={(e) => setMenuAt(e.currentTarget)}>{t('processes.table.columns')}</Button>
          {scope && <Button size="small" variant="outlined" onClick={() => onDetails(scope.bfc_node_id)}>{t('processes.table.details')}</Button>}
        </Box>)}>
      {ioError && <Alert severity="error" sx={{ mx: 2.5, mb: 1.5, flex: 'none' }}>{errorText(ioError)}</Alert>}
      {list.length === 0 ? (
        <Typography sx={{ px: 2.5, pb: 2.5, color: 'text.secondary' }}>{emptyText ?? t(mode === 'all' ? 'processes.table.noProcess'
          : scope ? 'processes.table.nothingBelow' : 'processes.empty')}</Typography>
      ) : (
        <Box sx={{ containerType: 'inline-size', flex: 'none' }}><Table size="small" stickyHeader aria-label={scope ? `${scope.hier_code} ${scope.node_name}` : t('processes.table.top')}
          sx={(th) => ({ '& th': { fontSize: 12.5, fontWeight: 600, color: th.vars.palette.brand.muted, whiteSpace: 'nowrap',
            bgcolor: th.vars.palette.background.paper }, '& td': { fontSize: 13.5, verticalAlign: 'top', py: 1.25, overflowWrap: 'anywhere' },
            '& .vb-lines': { display: 'none' }, [asLines]: { '& .vb-col': { display: 'none' }, '& .vb-lines': { display: 'grid' } },
            '& tr > :first-of-type': { pl: 2.5 }, '& tr > :last-of-type': { pr: 2.5 } })}>
          <TableHead><TableRow>
            <TableCell>{t('processes.table.name')}</TableCell>
            {anyFunction && <TableCell align="right">{t('processes.table.processes')}</TableCell>}
            {cols.map((c) => <TableCell key={c} className="vb-col">{t(`processes.table.col.${c}`)}</TableCell>)}
            {dfdOn && <TableCell>{t('processes.table.dfd')}</TableCell>}
          </TableRow></TableHead>
          <TableBody>
            {list.map((r) => {
              const n = counts.get(r.bfc_node_id) ?? { processes: 0, notReady: 0 };
              const parent = mode === 'all' ? byId.get(r.parent_bfc_node_id) : null;
              return (
                <TableRow key={r.bfc_node_id} hover selected={String(r.bfc_node_id) === String(selectedId)}
                  onClick={() => onOpen(r.bfc_node_id)} sx={{ cursor: 'pointer' }}>
                  <TableCell sx={{ minWidth: 200 }}>
                    <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
                      <LevelBadge level={r.level_no} label={t('processes.levelN', { n: r.level_no })} />
                      <Box sx={{ minWidth: 0 }}>
                        <Link component="button" type="button" underline="hover" color="inherit"
                          onClick={(e) => { e.stopPropagation(); onOpen(r.bfc_node_id); }}
                          sx={{ font: 'inherit', fontWeight: 600, textAlign: 'left', color: r.is_active ? 'text.primary' : 'text.disabled' }}>
                          <HierCode sx={{ mr: 0.5 }}>{r.hier_code}</HierCode>{' '}{r.node_name}</Link>
                        {parent && <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{parent.node_name}</Typography>}
                        {r.is_process && cols.length > 0 && (
                          <Box className="vb-lines" sx={{ gridTemplateColumns: 'max-content minmax(0,1fr)', columnGap: 1.5, rowGap: 0.5, mt: 0.75 }}>
                            {cols.map((c) => (
                              <Fragment key={c}>
                                <Box component="span" sx={(th) => ({ fontSize: 12.5, color: th.vars.palette.brand.muted })}>{t(`processes.table.col.${c}`)}</Box>
                                <Box sx={{ minWidth: 0 }}>{cell(r, c)}</Box>
                              </Fragment>))}
                          </Box>)}
                      </Box>
                      {!r.is_active && <Tag tone="neutral">{t('processes.retiredChip')}</Tag>}
                    </Box>
                  </TableCell>
                  {anyFunction && <TableCell align="right" sx={{ fontFamily: MONO }}>{r.is_process ? '' : n.processes}</TableCell>}
                  {cols.map((c) => <TableCell key={c} className="vb-col" sx={{ minWidth: COL_MIN[c] }}>{cell(r, c)}</TableCell>)}
                  {dfdOn && (
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                      {r.is_process
                        ? r.dfd_light && <DfdLight light={r.dfd_light} missing={r.dfd_missing ?? []} advised={r.dfd_advised ?? []} size="icon" />
                        : n.notReady > 0 && <Tag tone="caution">{t('processes.table.notReady', { n: n.notReady })}</Tag>}
                    </TableCell>)}
                </TableRow>
              );
            })}
          </TableBody>
        </Table></Box>)}
      <Menu anchorEl={menuAt} open={Boolean(menuAt)} onClose={() => setMenuAt(null)}>
        {offered.map((c) => (
          <MenuItem key={c} dense role="menuitemcheckbox" aria-checked={!hidden.has(c)} onClick={() => toggle(c)}>
            <Checkbox size="small" checked={!hidden.has(c)} tabIndex={-1} disableRipple sx={{ p: 0.5, mr: 1 }}
              slotProps={{ input: { 'aria-hidden': true } }} />
            <ListItemText>{t(`processes.table.col.${c}`)}</ListItemText>
          </MenuItem>))}
      </Menu>
    </Card>
  );
}
