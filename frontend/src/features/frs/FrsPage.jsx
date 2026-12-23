import { useMemo, useState } from 'react';
import { Link as RouterLink, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Link, Snackbar,
  Stack, TextField, Tooltip, Typography } from '@mui/material';
import AddRounded from '@mui/icons-material/AddRounded';
import { DataGrid } from '@mui/x-data-grid';
import { errorText } from '../../api/client';
import { appApi, frApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { useCanEdit } from '../../app/useCanEdit';
import { isHidden } from '../../app/launchScope';
import { useCodes } from '../../app/useCodes';
import { useComponents } from '../../app/useComponents';
import { ListImportActions } from '../../components/ImportWizard';
import { Card, Code, PurpleTile, Segmented, Tag, Tile } from '../../components/kit';
import { Page } from '../../components/Page';
import { t } from '../../i18n/t';
import { MONO } from '../../theme/theme';
import { ShowRetired, SimpleSelect } from '../processes/chartKit';
import { FrWarnings, GRID_SX, INTERFACE, TileRow, Toolbar, systemOptions } from './frKit';

const EMPTY = { fr_name: '', fr_type_code: '', application_id: '', description: '' };
const ERR_SX = { mb: 2, whiteSpace: 'pre-wrap' };
const firstLine = (v) => (v ?? '').split('\n')[0];

function AddFrDialog({ projectId, apps, systemsOn, onClose, onDone }) {
  const [f, setF] = useState(EMPTY);
  const [error, setError] = useState('');
  const { codes: types, options: typeOptions } = useCodes(projectId, 'FR_TYPE');
  const isInterface = types.find((c) => c.code === f.fr_type_code)?.behaviour_code === INTERFACE;
  const m = useMutation({
    // The number, status and the type's behaviour are set by the server (VB law 6).
    mutationFn: () => frApi.create(projectId, { fr_name: f.fr_name.trim(), fr_type_code: f.fr_type_code,
      application_id: !systemsOn || isInterface || f.application_id === '' ? null : f.application_id, description: f.description.trim() || null }),
    onSuccess: (fr) => { onDone(fr); onClose(); },
    onError: (err) => setError(errorText(err, t('common.saveFailed'))),
  });
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('frs.addTitle')}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={ERR_SX}>{error}</Alert>}
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField id="fr-new-name" label={t('frs.name')} required autoFocus value={f.fr_name}
            onChange={(e) => setF({ ...f, fr_name: e.target.value })} slotProps={{ htmlInput: { maxLength: 200 } }} />
          <SimpleSelect id="fr-new-type" label={t('frs.type')} value={f.fr_type_code}
            onChange={(v) => setF({ ...f, fr_type_code: v })} options={typeOptions().map((c) => ({ value: c.code, label: c.label }))} />
          {systemsOn && (isInterface
            ? <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('frs.interfaceSystem')}</Typography>
            : <SimpleSelect id="fr-new-system" label={t('frs.system')} value={f.application_id} allowEmpty
                emptyLabel={t('frs.noSystem')} onChange={(v) => setF({ ...f, application_id: v })} options={systemOptions(apps)} />)}
          <TextField id="fr-new-desc" label={t('frs.description')} multiline minRows={2} value={f.description}
            onChange={(e) => setF({ ...f, description: e.target.value })} slotProps={{ htmlInput: { maxLength: 4000 } }} />
          <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('frs.numberMinted')}</Typography>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('common.cancel')}</Button>
        {/* DR6a-P2: disabled while in flight, so a double click cannot create two */}
        <Button variant="contained" disabled={m.isPending || !f.fr_name.trim() || !f.fr_type_code}
          onClick={() => { setError(''); m.mutate(); }}>{t('common.create')}</Button>
      </DialogActions>
    </Dialog>
  );
}

// The register's views (D-52): untraced = no live BR link (the D-28 warning, re-based); unassigned = no system
// named yet (UF-3); an interface has a source and a target instead, so it is never in that view.
const FILTERS = ['all', 'untraced', 'unassigned'];

// The FR register (§4.4, D-28), the second tab of the BR–FR map (S6a-4).
export default function FrsPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const [showRetired, setShowRetired] = useState(false);
  // Control-C3: the control panel opens the register on a view (`?view=untraced`); anything else starts on all.
  const [params] = useSearchParams();
  const [filter, setFilter] = useState(FILTERS.includes(params.get('view')) ? params.get('view') : 'all');
  // VB-005 C3 L2: the untraced view is live FRs only (the server ignores the tick there), so it matches the panel.
  const withRetired = showRetired && filter !== 'untraced';
  const q = useQuery({ queryKey: keys.frList(projectId, filter, withRetired),
    queryFn: () => frApi.list(projectId, { includeRetired: withRetired, unlinked: filter === 'untraced',
      unassigned: filter === 'unassigned' }), placeholderData: (prev) => prev });
  const { isOn } = useComponents(projectId);
  const systemsOn = isOn('APPLICATION');
  const appsQ = useQuery({ queryKey: keys.applications(projectId), queryFn: () => appApi.list(projectId), enabled: systemsOn });
  const appById = useMemo(() => new Map((appsQ.data ?? []).map((a) => [a.application_id, a])), [appsQ.data]);
  const { getLabel: typeLabel } = useCodes(projectId, 'FR_TYPE');
  const { getLabel: statusLabel } = useCodes(projectId, 'FR_FULFILMENT_STATUS');
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState('');
  const [fileError, setFileError] = useState('');
  const [warnings, setWarnings] = useState([]);
  const rows = q.data ?? [];
  const activeCount = rows.filter((r) => r.is_active).length;
  const untracedCount = rows.filter((r) => r.is_active && r.br_count === 0).length;
  const unassignedCount = rows.filter((r) => r.is_active && !r.application_id && r.fr_type_behaviour !== INTERFACE).length;
  const unratedCount = rows.filter((r) => r.is_active && r.effort_days == null).length;

  const columns = [
    { field: 'fr_number', headerName: t('frs.number'), width: 120,
      renderCell: ({ row, value, tabIndex }) => (
        <Link component={RouterLink} to={links.fr(projectId, row.fr_id)} tabIndex={tabIndex} underline="hover"
          onClick={(e) => e.stopPropagation()}>
          <Code tone={row.is_active ? 'navy' : 'muted'}>{value}</Code></Link>) },
    { field: 'fr_name', headerName: t('frs.name'), flex: 1, minWidth: 220,
      renderCell: ({ row, value }) => (
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', height: '100%', minWidth: 0 }}>
          <Box component="span" sx={{ color: row.is_active ? 'inherit' : 'text.secondary',
            overflow: 'hidden', textOverflow: 'ellipsis' }}>{value}</Box>
          {!row.is_active && <Tag tone="neutral">{t('frs.retiredChip')}</Tag>}
        </Stack>) },
    { field: 'fr_type_code', headerName: t('frs.type'), width: 140,
      renderCell: ({ value }) => <Tag tone="navy">{typeLabel(value)}</Tag> },
    { field: 'br_numbers', headerName: t('frs.brs'), width: 200, valueGetter: (v) => (v ?? []).join(', '),
      renderCell: ({ row, value }) => (value
        ? <Tooltip title={row.br_numbers.length > 2 ? value : ''}><Box component="span"><Code tone="purple">{row.br_numbers.slice(0, 2).join(', ')}
          {row.br_numbers.length > 2 && ` +${row.br_numbers.length - 2}`}</Code></Box></Tooltip>
        : row.is_active && (
          <Tooltip title={t('frs.untracedTip')}>
            <Box component="span"><Tag tone="caution">{t('frs.untracedChip')}</Tag></Box>
          </Tooltip>)) },
    systemsOn && { field: 'application_id', headerName: t('frs.system'), flex: 1, minWidth: 200,
      valueGetter: (v) => (v ? `${appById.get(v)?.application_code ?? ''} ${appById.get(v)?.application_name ?? ''}` : ''),
      renderCell: ({ row }) => {
        if (row.application_id) {
          return (
            <Link component={RouterLink} to={links.application(projectId, row.application_id)} underline="hover"
              onClick={(e) => e.stopPropagation()} color="inherit" sx={{ display: 'inline-flex', gap: 0.75, alignItems: 'baseline', minWidth: 0 }}>
              <Code>{appById.get(row.application_id)?.application_code ?? ''}</Code>
              <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{appById.get(row.application_id)?.application_name ?? ''}</Box></Link>);
        }
        return row.fr_type_behaviour === INTERFACE
          ? <Tooltip title={t('frs.interfaceSystem')}><Box component="span" sx={{ color: 'text.secondary' }}>—</Box></Tooltip>
          : <Tag tone="neutral">{t('frs.noSystem')}</Tag>;
      } },
    { field: 'fulfilment_status_code', headerName: t('frs.status'), width: 170,
      renderCell: ({ value }) => <Tag tone="neutral">{statusLabel(value)}</Tag> },
    !isHidden('EFFORT') && { field: 'effort_days', headerName: t('frs.trace.effort'), width: 100, type: 'number',
      valueGetter: (v) => (v == null ? null : Number(v)),
      renderCell: ({ value }) => (value == null ? <Box component="span" sx={{ color: 'text.disabled' }}>—</Box>
        : <Box component="span" sx={{ fontFamily: MONO }}>{t('frs.trace.days', { d: value })}</Box>) },
    { field: 'description', headerName: t('frs.description'), flex: 1, minWidth: 180, valueGetter: (v) => firstLine(v) },
  ].filter(Boolean);

  return (
    <Page title={t('frs.title')} subtitle={t('frs.subtitle')} error={fileError || (q.error && errorText(q.error))}
      actions={(<>
        <ListImportActions projectId={projectId} target="function-requirements" canEdit={canEdit}
          onNotice={setNotice} onError={setFileError} />
        {canEdit && (
          <Button variant="contained" startIcon={<AddRounded />} onClick={() => setAdding(true)}>{t('frs.add')}</Button>)}
      </>)}>
      <FrWarnings warnings={warnings} onClose={() => setWarnings([])} />
      {!q.error && q.data && (
        <TileRow>
          <PurpleTile label={t('frs.tiles.shown')} value={activeCount} />
          <Tile label={t('frs.tiles.untraced')} value={untracedCount} tone={untracedCount ? 'caution' : undefined} note={t('frs.tiles.untracedNote')} />
          {systemsOn && <Tile label={t('frs.tiles.unassigned')} value={unassignedCount} note={t('frs.tiles.unassignedNote')} />}
          {!isHidden('EFFORT') && <Tile label={t('frs.tiles.unrated')} value={unratedCount} tone={unratedCount ? 'caution' : undefined} note={t('frs.tiles.unratedNote')} />}
        </TileRow>)}
      <Card>
        <Toolbar>
          {!q.error && (
            <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>{t('frs.count', { n: activeCount })}</Typography>)}
          <Box sx={{ flex: 1 }} />
          <Segmented size="sm" label={t('frs.filter.label')} value={filter} onChange={setFilter}
            options={FILTERS.filter((f) => f !== 'unassigned' || systemsOn).map((f) => ({ value: f, label: t(`frs.filter.${f}`) }))} />
          {filter === 'untraced'
            ? <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{t('frs.filter.untracedLiveOnly')}</Typography>
            : <ShowRetired id="fr-show-retired" checked={showRetired} onChange={setShowRetired} />}
        </Toolbar>
        {!q.error && (
          <DataGrid autoHeight rows={rows} getRowId={(r) => r.fr_id} columns={columns} loading={q.isLoading}
            disableRowSelectionOnClick hideFooterSelectedRowCount
            onRowClick={({ row }) => navigate(links.fr(projectId, row.fr_id))}
            localeText={{ noRowsLabel: t('frs.empty') }}
            initialState={{ sorting: { sortModel: [{ field: 'fr_number', sort: 'asc' }] } }}
            sx={GRID_SX} />)}
      </Card>
      {adding && <AddFrDialog projectId={projectId} apps={appsQ.data} systemsOn={systemsOn} onClose={() => setAdding(false)}
        onDone={(fr) => { qc.invalidateQueries({ queryKey: keys.frs(projectId) });
          qc.invalidateQueries({ queryKey: keys.frTrace() });
          qc.invalidateQueries({ queryKey: keys.appLinks() });
          qc.invalidateQueries({ queryKey: keys.applications(projectId) });
          setWarnings(fr.warnings ?? []); setNotice(t('frs.created', { number: fr.fr_number })); }} />}
      <Snackbar open={Boolean(notice)} autoHideDuration={4000} onClose={() => setNotice('')} message={notice} />
    </Page>
  );
}
