import { forwardRef, useEffect, useMemo, useRef, useState } from 'react';
import { Link as RouterLink, useParams, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent,
  DialogTitle, FormControlLabel, IconButton, InputAdornment, Slide, Snackbar, Stack, Switch, TextField, Tooltip,
  Typography, useMediaQuery } from '@mui/material';
import ArrowBackRounded from '@mui/icons-material/ArrowBackRounded';
import AddRounded from '@mui/icons-material/AddRounded';
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward';
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward';
import SearchIcon from '@mui/icons-material/Search';
import FlowIcon from '@mui/icons-material/AccountTreeOutlined';
import { RichTreeView } from '@mui/x-tree-view/RichTreeView';
import { TreeItem } from '@mui/x-tree-view/TreeItem';
import { useTreeItemModel } from '@mui/x-tree-view/hooks';
import { errorText, isStale } from '../../api/client';
import { bfcApi, brApi } from '../../api/scope';
import { useLeaveGuard } from '../../app/leaveGuard';
import { keys, links } from '../../app/links';
import { useCanEdit } from '../../app/useCanEdit';
import { useComponents } from '../../app/useComponents';
import { ListImportActions } from '../../components/ImportWizard';
import { LeaveDialog } from '../../components/LeaveDialog';
import { Page } from '../../components/Page';
import { Card, HierCode, InfoTip, LevelBadge, Segmented, Tag } from '../../components/kit';
import { MONO } from '../../theme/theme';
import { t } from '../../i18n/t';
import { FIRST_PROCESS_LEVEL, ShowRetired, blankToNull } from './chartKit';
import { FunctionTable, useChartIo } from './FunctionTable';
import { NodePanel } from './NodePanel';
import { CopyChartButton } from './StepDfd';
import { DfdLight, useDfdRule } from './DfdLight';
import { TreeHandle, useTreeWidth } from './TreeWidth';

function buildTree(rows) {
  const byId = new Map(rows.map((r) => [r.bfc_node_id, { ...r, children: [] }]));
  const roots = [];
  for (const n of byId.values()) {
    const parent = n.parent_bfc_node_id != null ? byId.get(n.parent_bfc_node_id) : null;
    (parent ? parent.children : roots).push(n);
  }
  return roots;
}

function filterRows(rows, text) {
  const q = text.trim().toLowerCase();
  if (!q) return rows;
  const byId = new Map(rows.map((r) => [r.bfc_node_id, r]));
  const keep = new Set();
  for (const r of rows) {
    if (r.hier_code.toLowerCase().includes(q) || r.node_name.toLowerCase().includes(q)) {
      for (let n = r; n && !keep.has(n.bfc_node_id); n = byId.get(n.parent_bfc_node_id)) keep.add(n.bfc_node_id);
    }
  }
  return rows.filter((r) => keep.has(r.bfc_node_id));
}

function notReadyRows(rows) {
  const byId = new Map(rows.map((r) => [r.bfc_node_id, r]));
  const keep = new Set();
  for (const r of rows) {
    if (!r.dfd_light || r.dfd_light === 'READY') continue;
    for (let n = r; n && !keep.has(n.bfc_node_id); n = byId.get(n.parent_bfc_node_id)) keep.add(n.bfc_node_id);
  }
  return rows.filter((r) => keep.has(r.bfc_node_id));
}

function countBelow(rows) {
  const byId = new Map(rows.map((r) => [r.bfc_node_id, r]));
  const n = new Map();
  for (const r of rows) {
    for (let p = byId.get(r.parent_bfc_node_id); p; p = byId.get(p.parent_bfc_node_id)) {
      n.set(p.bfc_node_id, (n.get(p.bfc_node_id) ?? 0) + 1);
    }
  }
  return n;
}

function countProcesses(rows) {
  const byId = new Map(rows.map((r) => [r.bfc_node_id, r]));
  const out = new Map();
  for (const r of rows) {
    if (!r.is_process || !r.is_active) continue;
    const late = r.dfd_light && r.dfd_light !== 'READY' ? 1 : 0;
    for (let p = byId.get(r.parent_bfc_node_id); p; p = byId.get(p.parent_bfc_node_id)) {
      const c = out.get(p.bfc_node_id) ?? { processes: 0, notReady: 0 };
      out.set(p.bfc_node_id, { processes: c.processes + 1, notReady: c.notReady + late });
    }
  }
  return out;
}

function NodeLabel({ node }) {
  const { projectId } = useParams();
  const [params] = useSearchParams();
  const selected = params.get('node') === String(node.bfc_node_id);
  const flowable = node.is_active && !node.is_process && node.level_no >= FIRST_PROCESS_LEVEL - 1;
  return (
    <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', minWidth: 0, minHeight: 28 }}>
      <Box component="span" sx={{ flex: 'none', display: 'inline-flex' }}>
        <LevelBadge level={node.level_no} label={t('processes.levelN', { n: node.level_no })} /></Box>
      <Box component="span" sx={{ flex: '1 1 0', minWidth: 0, whiteSpace: 'normal', overflowWrap: 'anywhere', lineHeight: 1.4, py: 0.25,
        fontSize: 13.5, fontWeight: node.level_no <= 2 || selected ? 700 : 500, color: node.is_active ? 'text.primary' : 'text.disabled' }}>
        <HierCode sx={{ mr: 0.25 }}>{node.hier_code}</HierCode>{' '}{node.node_name}</Box>
      {!node.is_active && <Tag tone="neutral" size="lg" sx={{ height: 22, flex: 'none' }}>{t('processes.retiredChip')}</Tag>}
      {flowable && (
        <Tooltip title={t('processes.openFlow')}>
          <IconButton size="small" className="vb-row-extra" component={RouterLink} to={links.dfd(projectId, node.bfc_node_id)}
            aria-label={t('processes.openFlowFor', { name: node.node_name })} sx={{ flex: 'none', p: 0.25 }}
            onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}>
            <FlowIcon sx={{ fontSize: 17 }} /></IconButton>
        </Tooltip>
      )}
      {node.is_process && node.dfd_light && <Box component="span" sx={{ flex: 'none', display: 'inline-flex' }}>
        <DfdLight light={node.dfd_light} missing={node.dfd_missing} advised={node.dfd_advised ?? []} size="icon" /></Box>}
      {node.below > 0 && <Box component="span" sx={(th) => ({ fontFamily: MONO, fontSize: 12.5, flex: 'none',
        color: th.vars.palette.brand.muted })}>{node.below}</Box>}
    </Stack>
  );
}

const treeSx = (th) => ({
  display: 'flex', flexDirection: 'column', gap: '2px',
  '& .MuiTreeItem-content': { minHeight: 36, borderRadius: '14px', py: 0.25, pr: 1.25 },
  '& .MuiTreeItem-content:hover': { bgcolor: th.vars.palette.brand.selected },
  '& .MuiTreeItem-content[data-selected], & .MuiTreeItem-content[data-selected]:hover, & .MuiTreeItem-content[data-selected][data-focused]': {
    bgcolor: th.vars.palette.brand.purpleTint, outline: `1px solid ${th.vars.palette.brand.ftcViolet}` },
  '& .MuiTreeItem-iconContainer': { color: th.vars.palette.brand.muted },
  // D-63: the flow icon shows on hover, focus or selection only; its place is kept, so a wrapped name stays still under the mouse
  '& .vb-row-extra': { visibility: 'hidden' },
  '& .MuiTreeItem-content:hover .vb-row-extra, & .MuiTreeItem-content:focus-within .vb-row-extra, & .MuiTreeItem-content[data-focused] .vb-row-extra, & .MuiTreeItem-content[data-selected] .vb-row-extra':
    { visibility: 'visible' },
  '& .MuiTreeItem-groupTransition': { display: 'flex', flexDirection: 'column', gap: '2px' },
});

const NodeItem = forwardRef(function NodeItem(props, ref) {
  const node = useTreeItemModel(props.itemId);
  return <TreeItem {...props} ref={ref} label={node ? <NodeLabel node={node} /> : props.label} />;
});

function AddNodeDialog({ projectId, parent, bfcSet, onDone, onClose }) {
  const level = parent ? parent.level_no + 1 : 1;
  const [name, setName] = useState('');
  const [purpose, setPurpose] = useState('');
  const [isProcess, setIsProcess] = useState(false);
  const [error, setError] = useState('');
  const m = useMutation({
    mutationFn: () => bfcApi.create(projectId, { parent_bfc_node_id: parent?.bfc_node_id ?? null,
      node_name: name.trim(), purpose_desc: blankToNull(purpose), is_process: isProcess, bfc_set: bfcSet }),
    onSuccess: (row) => { onDone(row); onClose(); },
    onError: (err) => setError(errorText(err, t('common.saveFailed'))),
  });
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{parent ? t('processes.addChildTitle', { parent: `${parent.hier_code} ${parent.node_name}` })
        : t('processes.addTopTitle')}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2, whiteSpace: 'pre-wrap' }}>{error}</Alert>}
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('processes.newLevel', { n: level })}</Typography>
          <TextField id="add-node-name" label={t('processes.name')} required autoFocus value={name}
            onChange={(e) => setName(e.target.value)} slotProps={{ htmlInput: { maxLength: 200 } }} />
          <TextField id="add-node-purpose" label={t('processes.purpose')} multiline minRows={2} value={purpose}
            onChange={(e) => setPurpose(e.target.value)} slotProps={{ htmlInput: { maxLength: 4000 } }} />
          {level >= FIRST_PROCESS_LEVEL && (
            <Box>
              <FormControlLabel label={t('processes.isProcess')}
                control={<Checkbox id="add-node-process" checked={isProcess} onChange={(e) => setIsProcess(e.target.checked)} />} />
              <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{t('processes.addProcessHelp')}</Typography>
            </Box>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('common.cancel')}</Button>
        <Button variant="contained" disabled={!name.trim() || m.isPending}
          onClick={() => { setError(''); m.mutate(); }}>{t('common.create')}</Button>
      </DialogActions>
    </Dialog>
  );
}

export default function ProcessesPage() {
  const canEdit = useCanEdit();
  const { projectId } = useParams();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const selectedId = params.get('node');
  const { isOn } = useComponents(projectId);
  const wide = useMediaQuery('(min-width:1100px)');
  const bfcSet = params.get('set') === 'AS_IS' && isOn('AS_IS') ? 'AS_IS' : 'TO_BE';
  const [showRetired, setShowRetired] = useState(false);
  const [filter, setFilter] = useState('');
  const [notReadyOnly, setNotReadyOnly] = useState(params.get('view') === 'notready');
  const [expanded, setExpanded] = useState(null);
  const [tableMode, setTableMode] = useState('level');
  const [adding, setAdding] = useState(null);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const guardRef = useRef(null);
  const [leave, setLeave] = useLeaveGuard(() => {
    const state = guardRef.current?.get();
    return state && (state.count > 0 || state.draft) ? state : null;
  });
  const [leaveSaving, setLeaveSaving] = useState(false);
  const treeBoxRef = useRef(null);
  const { gridProps, handleProps } = useTreeWidth(wide);

  const guarded = (go) => {
    const state = guardRef.current?.get();
    if (state && state.count > 0) setLeave({ state: { ...state, draft: false }, go });
    else go();
  };

  const treeQ = useQuery({ queryKey: [...keys.tree(projectId), { retired: showRetired, set: bfcSet }],
    queryFn: () => bfcApi.tree(projectId, showRetired, bfcSet) });
  const brsQ = useQuery({ queryKey: [...keys.brs(projectId), { retired: true }], queryFn: () => brApi.list(projectId, true) });
  const rows = useMemo(() => treeQ.data ?? [], [treeQ.data]);
  const rowById = useMemo(() => new Map(rows.map((r) => [String(r.bfc_node_id), r])), [rows]);
  const dfdOn = bfcSet === 'AS_IS' ? isOn('AS_IS') : isOn('TO_BE_DFD');
  const chartIo = useChartIo(projectId, rows, dfdOn);
  const processCounts = useMemo(() => countProcesses(rows), [rows]);
  const { ruleFor } = useDfdRule(projectId);
  const lightFilter = dfdOn && notReadyOnly;
  const shown = useMemo(() => filterRows(lightFilter ? notReadyRows(rows) : rows, filter), [rows, filter, lightFilter]);
  const items = useMemo(() => {
    const below = countBelow(rows);
    return buildTree(shown.map((r) => ({ ...r, below: below.get(r.bfc_node_id) ?? 0 })));
  }, [rows, shown]);
  const selected = selectedId ? rowById.get(selectedId) ?? null : null;
  // UF-1: the right side is a table of the level below a function; a process — or a function's own details — slides
  // over the whole of it (L5-1). `in` remembers the table a process was opened from (0 = the top), so closing returns to that table.
  const panelOpen = Boolean(selected && (selected.is_process || params.get('panel') === '1'));
  const parentRow = selected ? rowById.get(String(selected.parent_bfc_node_id)) ?? null : null;
  const openedIn = params.get('in');
  const scope = !selected ? null : !selected.is_process ? selected
    : openedIn === '0' ? null : (openedIn && rowById.get(openedIn)) || parentRow;
  const trail = useMemo(() => {
    if (!selected) return undefined;
    const chain = [];
    for (let n = selected; n; n = n.parent_bfc_node_id != null ? rowById.get(String(n.parent_bfc_node_id)) : null) chain.unshift(n);
    return chain.map((n) => ({ label: `${n.hier_code} ${n.node_name}`,
      to: n === selected ? null : links.node(projectId, n.bfc_node_id, bfcSet) }));
  }, [selected, rowById, projectId, bfcSet]);
  const filtering = filter.trim() !== '' || lightFilter;
  const expandedItems = filtering || expanded === null ? rows.map((r) => String(r.bfc_node_id)) : expanded;

  const selectNow = (id, extra = {}) => {
    setError('');
    const next = new URLSearchParams(params);
    if (id) next.set('node', id); else next.delete('node');
    for (const k of ['in', 'panel']) if (extra[k] != null) next.set(k, extra[k]); else next.delete(k);
    setParams(next);
  };
  const openFromTable = (id) => guarded(() => selectNow(String(id),
    rowById.get(String(id))?.is_process ? { in: scope?.bfc_node_id ?? 0 } : {}));
  const openDetails = (id) => guarded(() => selectNow(String(id), { panel: 1 }));
  const closeNow = () => selectNow(scope ? String(scope.bfc_node_id) : null);
  const closePanel = () => guarded(closeNow);
  const afterGone = () => (selected?.is_process ? closeNow() : selectNow(parentRow ? String(parentRow.bfc_node_id) : null));
  const select = (id) => { if (String(id ?? '') !== String(selectedId ?? '')) guarded(() => selectNow(id)); };
  const chooseSet = (v) => guarded(() => { const next = new URLSearchParams(); if (v === 'AS_IS') next.set('set', 'AS_IS'); setParams(next); });

  useEffect(() => { if (!wide && selectedId) window.scrollTo({ top: 0 }); }, [wide, selectedId]);

  useEffect(() => {
    if (!wide || !selectedId) return;
    const el = treeBoxRef.current?.querySelector('[aria-selected="true"]');
    el?.scrollIntoView({ block: 'nearest' });
  }, [wide, selectedId, rows.length]);

  const siblings = selected?.is_active ? rows.filter((r) => r.is_active
    && r.parent_bfc_node_id === selected.parent_bfc_node_id).sort((a, b) => a.seq_no - b.seq_no) : [];
  const pos = selected ? siblings.findIndex((s) => s.bfc_node_id === selected.bfc_node_id) + 1 : 0;
  const reorder = useMutation({
    // The freshest version we know: the panel's copy is newer than the tree's right after a save.
    mutationFn: (to) => bfcApi.reorder(selected.bfc_node_id, { new_seq_no: to, row_version: Math.max(selected.row_version,
      qc.getQueryData(keys.node(selected.bfc_node_id))?.row_version ?? 0) }),
    onSuccess: (row) => {
      qc.invalidateQueries({ queryKey: keys.tree(projectId) });
      qc.setQueryData(keys.node(row.bfc_node_id), row);
      setNotice(t('processes.reordered', { code: row.hier_code }));
    },
    onError: (err) => {
      qc.invalidateQueries({ queryKey: keys.tree(projectId) });
      setError(isStale(err) ? t('processes.staleAction') : errorText(err, t('common.saveFailed')));
    },
  });

  const nodeBrs = selected ? (brsQ.data ?? []).filter((b) => b.bfc_node_id === selected.bfc_node_id) : [];
  const br = nodeBrs.find((b) => b.is_active) ?? nodeBrs[nodeBrs.length - 1] ?? null;
  const path = useMemo(() => {
    const out = [];
    for (let p = selected && rowById.get(String(selected.parent_bfc_node_id)); p && out.length < 10;
      p = rowById.get(String(p.parent_bfc_node_id))) out.unshift(p.node_name);
    return out;
  }, [selected, rowById]);
  const hasChildren = Boolean(selected && rows.some((r) => r.is_active && r.parent_bfc_node_id === selected.bfc_node_id));
  const nextProcess = selected ? rows.slice(rows.findIndex((r) => r.bfc_node_id === selected.bfc_node_id) + 1)
    .find((r) => r.is_process && r.is_active) : null;
  const canAddChild = Boolean(selected?.is_active && !selected.is_process);

  const column = wide ? { position: 'sticky', top: 12, height: 'calc(100dvh - 24px)', minHeight: 420 } : {};
  const showTree = wide || !selected;
  const showRight = wide || Boolean(selected);
  const showTable = wide || !panelOpen;

  const panelBoxRef = useRef(null);
  const tableBoxRef = useRef(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    const inTree = treeBoxRef.current?.contains(document.activeElement);
    if (!inTree && panelOpen) panelBoxRef.current?.focus({ preventScroll: true });
    else if (!inTree && wasOpen.current) tableBoxRef.current?.focus({ preventScroll: true });
    wasOpen.current = panelOpen;
  }, [panelOpen, selectedId]);

  const panel = panelOpen && (
    <Box ref={panelBoxRef} tabIndex={-1} role="region" aria-label={`${selected.hier_code} ${selected.node_name}`}
      onKeyDown={(e) => { if (e.key === 'Escape' && !e.defaultPrevented) closePanel(); }}
      sx={{ outline: 'none', display: 'flex', flexDirection: 'column', minWidth: 0,
        ...(wide ? { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, zIndex: 2 } : {}) }}>
      <NodePanel key={selected.bfc_node_id} projectId={projectId} nodeId={selected.bfc_node_id} wide={wide}
        path={path} br={br} dfd={{ light: selected.dfd_light, missing: selected.dfd_missing ?? [], advised: selected.dfd_advised ?? [], rule: ruleFor(bfcSet) ?? [] }}
        hasChildren={hasChildren} processesBelow={processCounts.get(selected.bfc_node_id)?.processes ?? 0}
        showRetired={showRetired} guardRef={guardRef} onClose={closePanel}
        onNext={nextProcess ? () => selectNow(String(nextProcess.bfc_node_id), openedIn ? { in: openedIn } : {}) : null}
        onNotice={setNotice} onGone={afterGone} />
    </Box>
  );

  return (
    <Page title={t('processes.title')} subtitle={t(bfcSet === 'AS_IS' ? 'processes.subtitleAsIs' : 'processes.subtitle')}
      crumb={trail}
      error={error || (treeQ.error && errorText(treeQ.error)) || (brsQ.error && errorText(brsQ.error))}
      actions={<>
        {isOn('AS_IS') && (
          <Segmented label={t('processes.chart.label')} value={bfcSet} onChange={chooseSet}
            options={['TO_BE', 'AS_IS'].map((v) => ({ value: v, label: t(`processes.chart.${v}`) }))} />
        )}
        {bfcSet === 'TO_BE' && (
          <ListImportActions projectId={projectId} target="business-functions" canEdit={canEdit}
            exportLabel="data.import.exportFunctions" importLabel="data.import.importFunctions"
            onNotice={setNotice} onError={setError} />)}
        <ListImportActions projectId={projectId} target="business-requirements" canEdit={canEdit}
          exportLabel="data.import.exportBrs" importLabel="data.import.importBrs"
          onNotice={setNotice} onError={setError} />
        {canEdit && <Button variant="contained" startIcon={<AddRounded />}
          onClick={() => { setError(''); setAdding({ parent: null }); }}>{t('processes.addTop')}</Button>}
      </>}>
      <Box {...gridProps}>
        {showTree && (
          <Card title={t('processes.hierarchy')} sx={column}
            bodySx={{ gap: 1.25, px: 1.5, minHeight: 0, ...(wide ? { overflow: 'hidden' } : {}) }}>
            <Box sx={{ px: 1, display: 'flex', flexDirection: 'column', gap: 1, flex: 'none' }}>
              <Stack direction="row" spacing={0.25} sx={{ alignItems: 'center', minWidth: 0 }}>
                <TextField fullWidth size="small" id="bfc-filter" placeholder={t('processes.filter')} value={filter}
                  onChange={(e) => setFilter(e.target.value)} sx={{ minWidth: 0, mr: 0.75 }}
                  slotProps={{ htmlInput: { 'aria-label': t('processes.filter') },
                    input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> } }} />
                {canEdit && <>
                  <Tooltip title={t('processes.addChild')}>
                    <span>
                      <IconButton size="small" aria-label={t('processes.addChild')} disabled={!canAddChild}
                        onClick={() => { setError(''); setAdding({ parent: selected }); }}><AddRounded fontSize="small" /></IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title={t('processes.moveUp')}>
                    <span>
                      <IconButton size="small" aria-label={t('processes.moveUp')} disabled={pos <= 1 || reorder.isPending}
                        onClick={() => reorder.mutate(pos - 1)}><ArrowUpwardIcon fontSize="small" /></IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title={t('processes.moveDown')}>
                    <span>
                      <IconButton size="small" aria-label={t('processes.moveDown')}
                        disabled={!pos || pos >= siblings.length || reorder.isPending}
                        onClick={() => reorder.mutate(pos + 1)}><ArrowDownwardIcon fontSize="small" /></IconButton>
                    </span>
                  </Tooltip>
                  <InfoTip title={t('processes.reorderHelp')} />
                </>}
              </Stack>
              <Stack direction="row" useFlexGap sx={{ alignItems: 'center', flexWrap: 'wrap', columnGap: 1, rowGap: 0.5 }}>
                <ShowRetired id="bfc-show-retired" checked={showRetired} onChange={setShowRetired} />
                {dfdOn && (
                  <Stack direction="row" sx={{ alignItems: 'center' }}>
                    <FormControlLabel label={t('processes.dfdLight.notReadyOnly')} sx={{ mr: 0 }}
                      control={<Switch id="bfc-not-ready" checked={notReadyOnly} onChange={(e) => setNotReadyOnly(e.target.checked)} />} />
                    <InfoTip title={t('processes.dfdLight.notReadyOnlyInfo')} />
                  </Stack>)}
              </Stack>
            </Box>
            {!treeQ.isLoading && rows.length === 0 && (
              <Box sx={{ px: 1, py: 2 }}>
                <Typography sx={{ color: 'text.secondary', mb: 1.5 }}>
                  {t(bfcSet === 'AS_IS' ? 'processes.emptyAsIs' : 'processes.empty')}</Typography>
                {canEdit && !showRetired && isOn('AS_IS') && (
                  <CopyChartButton projectId={projectId} toSet={bfcSet} fromSet={bfcSet === 'AS_IS' ? 'TO_BE' : 'AS_IS'}
                    onCopied={() => { qc.invalidateQueries({ queryKey: keys.tree(projectId) });
                      qc.invalidateQueries({ queryKey: keys.brs(projectId) }); setNotice(t('processes.chart.copied')); }} />)}
              </Box>
            )}
            {filtering && rows.length > 0 && items.length === 0 && (
              <Typography sx={{ color: 'text.secondary', px: 1, py: 2 }}>
                {t(lightFilter && filter.trim() === '' ? 'processes.dfdLight.allReady' : 'processes.noMatch')}</Typography>
            )}
            <Box ref={treeBoxRef} sx={{ minWidth: 0, minHeight: 0, flex: 1, overflowX: 'hidden', overflowY: wide ? 'auto' : 'visible' }}>
              <RichTreeView items={items} getItemId={(n) => String(n.bfc_node_id)} getItemLabel={(n) => `${n.hier_code} ${n.node_name}`}
                getItemChildren={(n) => n.children} slots={{ item: NodeItem }}
                selectedItems={selectedId} onSelectedItemsChange={(_, id) => select(id)}
                expandedItems={expandedItems} onExpandedItemsChange={(_, ids) => { if (!filtering) setExpanded(ids); }}
                expansionTrigger="iconContainer" sx={treeSx} />
            </Box>
          </Card>
        )}
        {wide && <TreeHandle {...handleProps} sx={column} />}
        {showRight && (
          <Box sx={{ ...column, display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0, ...(wide ? { overflow: 'hidden' } : {}) }}>
            {!wide && (
              <Button startIcon={<ArrowBackRounded />} sx={{ alignSelf: 'flex-start' }}
                onClick={() => (panelOpen ? closePanel() : select(null))}>
                {t(panelOpen ? 'processes.panel.close' : 'processes.backChart')}</Button>)}
            {selectedId && !selected && !treeQ.isLoading && (
              <Alert severity="info">{t('processes.notInTree')}</Alert>)}
            {showTable && !treeQ.isLoading && (
              <Box ref={tableBoxRef} tabIndex={-1} inert={wide && panelOpen ? '' : undefined}
                sx={{ outline: 'none', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
                <FunctionTable projectId={projectId} rows={shown} scope={scope} selectedId={selectedId} io={chartIo.io}
                  mode={tableMode} onMode={setTableMode} ioLoading={chartIo.loading} ioError={chartIo.error} dfdOn={dfdOn} counts={processCounts}
                  emptyText={filtering ? t('processes.noMatch') : null}
                  onOpen={openFromTable} onDetails={openDetails} sx={wide ? { maxHeight: '100%' } : undefined} />
              </Box>)}
            {panel && (wide ? <Slide in appear direction="left" timeout={200}>{panel}</Slide> : panel)}
          </Box>
        )}
      </Box>
      {adding && (
        <AddNodeDialog projectId={projectId} parent={adding.parent} bfcSet={bfcSet} onClose={() => setAdding(null)}
          onDone={(row) => {
            qc.invalidateQueries({ queryKey: keys.tree(projectId) });
            qc.invalidateQueries({ queryKey: keys.brs(projectId) });
            qc.invalidateQueries({ queryKey: keys.flows(projectId) });
            if (expanded && adding.parent) setExpanded([...expanded, String(adding.parent.bfc_node_id)]);
            select(String(row.bfc_node_id));
            setNotice(t('processes.created', { code: row.hier_code }));
          }} />
      )}
      <LeaveDialog pending={leave} saving={leaveSaving} onStay={() => setLeave(null)}
        onDiscard={() => { const go = leave.go; guardRef.current?.get().discardAll(); setLeave(null); go(); }}
        onSave={async () => {
          setLeaveSaving(true);
          const ok = await guardRef.current?.get().saveAll();
          setLeaveSaving(false);
          const go = leave.go;
          setLeave(null);
          if (ok) go();
        }} />
      <Snackbar open={Boolean(notice)} autoHideDuration={3500} onClose={() => setNotice('')} message={notice} />
    </Page>
  );
}
