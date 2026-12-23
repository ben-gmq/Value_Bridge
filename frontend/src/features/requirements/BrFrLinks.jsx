import { useMemo, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Link, Stack, TextField,
  Typography } from '@mui/material';
import AddRounded from '@mui/icons-material/AddRounded';
import CloseRounded from '@mui/icons-material/CloseRounded';
import EditRounded from '@mui/icons-material/EditRounded';
import LinkRounded from '@mui/icons-material/LinkRounded';
import { errorText, isStale } from '../../api/client';
import { appApi, brApi, frApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { refreshScope } from '../../app/refreshScope';
import { useCodes } from '../../app/useCodes';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { Code, SectionLabel, Tag } from '../../components/kit';
import { t, tOr } from '../../i18n/t';
import { PickDialog, SimpleSelect } from '../processes/chartKit';
import { EditNoteDialog, NoteField } from './CoverageNote';
import { INTERFACE, systemOptions, warningList } from '../frs/frKit';
import { NOT_USED } from './reqKit';

const ERR_SX = { whiteSpace: 'pre-wrap' };

// The systems an FR may name, this requirement's own first; the others say they are not on it (a warning, UF-3).
function rankedSystems(apps, brSystems, current) {
  const mine = new Set(brSystems.filter((s) => s.fit_behaviour !== NOT_USED).map((s) => s.application_id));
  const all = systemOptions(apps, current);
  return [...all.filter((o) => mine.has(o.value)),
    ...all.filter((o) => !mine.has(o.value)).map((o) => ({ ...o, label: t('requirements.frs.otherSystem', { system: o.label }) }))];
}

function NewFrDialog({ projectId, br, apps, brSystems, systemsOn, onClose, onDone }) {
  const [f, setF] = useState({ fr_name: '', fr_type_code: '', application_id: '', description: '' });
  const [error, setError] = useState('');
  const { codes: types, options: typeOptions } = useCodes(projectId, 'FR_TYPE');
  const isInterface = types.find((c) => c.code === f.fr_type_code)?.behaviour_code === INTERFACE;
  const m = useMutation({
    // One step: the FR is created and linked to this BR (Q-20). Number, status and behaviour are the server's (law 6).
    mutationFn: () => frApi.create(projectId, { fr_name: f.fr_name.trim(), fr_type_code: f.fr_type_code,
      application_id: systemsOn && !isInterface && f.application_id !== '' ? f.application_id : null,
      description: f.description.trim() || null, br_id: br.br_id }),
    onSuccess: (fr) => { onDone(fr); onClose(); },
    onError: (err) => setError(errorText(err, t('common.saveFailed'))),
  });
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('requirements.frs.newTitle', { br: br.br_number })}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2, ...ERR_SX }}>{error}</Alert>}
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField id="brfr-new-name" label={t('frs.name')} required autoFocus value={f.fr_name}
            onChange={(e) => setF({ ...f, fr_name: e.target.value })} slotProps={{ htmlInput: { maxLength: 200 } }} />
          <SimpleSelect id="brfr-new-type" label={t('frs.type')} value={f.fr_type_code}
            onChange={(v) => setF({ ...f, fr_type_code: v })} options={typeOptions().map((c) => ({ value: c.code, label: c.label }))} />
          {systemsOn && (isInterface
            ? <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('frs.interfaceSystem')}</Typography>
            : <SimpleSelect id="brfr-new-system" label={t('frs.system')} value={f.application_id} allowEmpty
                emptyLabel={t('frs.noSystem')} onChange={(v) => setF({ ...f, application_id: v })}
                options={rankedSystems(apps, brSystems)} />)}
          <TextField id="brfr-new-desc" label={t('frs.description')} multiline minRows={2} value={f.description}
            onChange={(e) => setF({ ...f, description: e.target.value })} slotProps={{ htmlInput: { maxLength: 4000 } }} />
          <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('requirements.frs.newHint', { br: br.br_number })}</Typography>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('common.cancel')}</Button>
        {/* disabled while in flight, so a double click cannot create two (DR6a-P2) */}
        <Button variant="contained" disabled={m.isPending || !f.fr_name.trim() || !f.fr_type_code}
          onClick={() => { setError(''); m.mutate(); }}>{t('common.create')}</Button>
      </DialogActions>
    </Dialog>
  );
}

/**
 * The function requirements one business requirement maps to (D-52) — the stored BR ↔ FR links, made here and on the
 * FR's page. Each row: the FR, its type, the one system it is built in (UF-3; an interface FR has a source and a
 * target instead; hidden when APPLICATION is off), its coverage note, and unlink. Every action is immediate — none of
 * it is part of the process panel's one Save (Slice 10a). A system this requirement does not use is marked, with the
 * one explicit fix where there is one; nothing is ever changed implicitly.
 */
export function BrFrLinks({ projectId, br, disabled, systemsOn, warnings, setWarnings, onNotice, bare = false }) {
  const qc = useQueryClient();
  const brId = br.br_id;
  const { getLabel: typeLabel } = useCodes(projectId, 'FR_TYPE');
  const q = useQuery({ queryKey: keys.brFrs(brId), queryFn: () => frApi.ofBr(brId) });
  const rows = useMemo(() => q.data ?? [], [q.data]);
  // The BR's own systems — the same query (and cache) as its Systems list.
  const brSystemsQ = useQuery({ queryKey: keys.brSystems(brId), queryFn: () => brApi.systems(brId), enabled: systemsOn });
  const brSystems = brSystemsQ.data ?? [];
  const appsQ = useQuery({ queryKey: keys.applications(projectId), queryFn: () => appApi.list(projectId), enabled: systemsOn && !disabled });
  const frsQ = useQuery({ queryKey: keys.frList(projectId), queryFn: () => frApi.list(projectId),
    enabled: !disabled });
  const [linking, setLinking] = useState(false);
  const [note, setNote] = useState('');
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [error, setError] = useState('');

  const linkedIds = new Set(rows.map((r) => r.fr_id));
  const linkOptions = (frsQ.data ?? []).filter((f) => f.is_active && !linkedIds.has(f.fr_id));

  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.frTrace() });          // this list and the Coverage panel
    qc.invalidateQueries({ queryKey: keys.frs(projectId) });     // the register's BR numbers and systems
    qc.invalidateQueries({ queryKey: ['fr'] });                  // an FR page opened before
    qc.invalidateQueries({ queryKey: keys.appLinks() });         // the BR's systems and the systems' pages
    qc.invalidateQueries({ queryKey: keys.applications(projectId) });
    refreshScope(qc, projectId);
  };
  const took = (res) => { const l = warningList(res?.warnings).filter((w) => w.frs.length); if (l.length) setWarnings(() => l); };
  const fail = (err) => {
    refresh();
    setError(isStale(err) ? t('requirements.frs.stale') : errorText(err, t('common.saveFailed')));
  };
  // Drop the FR an action has dealt with from the warnings it answered.
  const settle = (frNumber) => setWarnings((ws) => ws.flatMap((w) => {
    if (!w.frs.includes(frNumber)) return [w];
    const frs = w.frs.filter((n) => n !== frNumber);
    return frs.length ? [{ ...w, frs }] : [];
  }));

  const unlink = useMutation({
    mutationFn: (row) => frApi.unlinkFromBr(brId, row.br_function_requirement_id, row.row_version),
    onSuccess: (res, row) => { setRemoving(null); setError(''); refresh(); took(res);
      onNotice?.(t('requirements.frs.unlinked', { fr: row.fr_number })); },
    onError: (err) => { setRemoving(null); fail(err); },
  });
  const setSystem = useMutation({
    mutationFn: ({ row, applicationId }) => frApi.update(row.fr_id, { row_version: row.fr_row_version, application_id: applicationId }),
    onSuccess: (res, { row }) => { setError(''); refresh(); settle(row.fr_number); took(res); },
    onError: fail,
  });
  const addSystem = useMutation({
    mutationFn: (row) => brApi.addSystem(brId, { application_id: row.application_id }),
    onSuccess: (res, row) => { setError(''); refresh(); settle(row.fr_number); took(res); },
    onError: fail,
  });
  const busy = unlink.isPending || setSystem.isPending || addSystem.isPending;

  const systemLine = (row) => {
    if (row.fr_type_behaviour === INTERFACE) {
      return <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('frs.interfaceSystem')}</Typography>;
    }
    const ruledOut = row.application_id != null && row.system_fit === NOT_USED;
    const unlisted = row.application_id != null && row.system_fit == null;
    const current = row.application_id != null
      ? { application_id: row.application_id, application_code: row.application_code, application_name: row.application_name } : null;
    return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', minWidth: 0 }}>
        {disabled ? (
          <Typography sx={{ fontSize: 13, color: 'text.secondary', display: 'inline-flex', gap: 0.75, alignItems: 'baseline' }}>
            {t('frs.system')}:
            {current ? (
              <Link component={RouterLink} to={links.application(projectId, row.application_id)} underline="hover" color="inherit"
                sx={{ display: 'inline-flex', gap: 0.75, alignItems: 'baseline' }}>
                <Code sx={{ fontSize: 12.5 }}>{row.application_code}</Code>{row.application_name}</Link>
            ) : <span>{t('frs.noSystem')}</span>}
          </Typography>
        ) : (
          <Box sx={{ width: 300, maxWidth: '100%' }}>
            <SimpleSelect id={`brfr-sys-${row.br_function_requirement_id}`} label={t('frs.system')} disabled={busy}
              value={row.application_id ?? ''} allowEmpty emptyLabel={t('frs.noSystem')}
              options={rankedSystems(appsQ.data, brSystems, current)}
              onChange={(v) => {
                const next = v === '' ? null : v;
                if (next === (row.application_id ?? null)) return;
                setError('');
                setSystem.mutate({ row, applicationId: next });
              }} />
          </Box>)}
        {ruledOut && <Tag tone="caution" size="lg">{t('requirements.frs.systemNotUsed')}</Tag>}
        {unlisted && <Tag tone="caution" size="lg">{t('requirements.frs.systemNotListed')}</Tag>}
        {unlisted && !disabled && (
          <Button size="small" variant="outlined" disabled={busy} onClick={() => { setError(''); addSystem.mutate(row); }}>
            {t('requirements.frs.addSystem', { system: row.application_code })}</Button>)}
      </Box>
    );
  };

  return (
    <Box component="section" aria-labelledby={bare ? undefined : `brfr-title-${brId}`} aria-label={bare ? t('requirements.frs.title') : undefined}
      sx={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
      {/* `bare`: inside the process panel's section already titled "Function requirements" (10e), only the actions show */}
      {(!bare || !disabled) && <SectionLabel action={!disabled && (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          <Button size="small" variant="outlined" startIcon={<LinkRounded />}
            onClick={() => { setError(''); setNote(''); setLinking(true); }}>{t('requirements.frs.link')}</Button>
          <Button size="small" variant="outlined" startIcon={<AddRounded />}
            onClick={() => { setError(''); setCreating(true); }}>{t('requirements.frs.new')}</Button>
        </Box>)}>
        {!bare && <Box component="span" id={`brfr-title-${brId}`}>{t('requirements.frs.title')}</Box>}
      </SectionLabel>}

      {warnings.map((w) => (
        <Alert key={w.code} severity="warning" sx={ERR_SX} onClose={() => setWarnings((ws) => ws.filter((x) => x.code !== w.code))}>
          {tOr(`requirements.frs.warn.${w.code}`, { frs: w.frs.join(', ') }, w.code)}</Alert>
      ))}
      {error && <Alert severity="error" sx={ERR_SX} onClose={() => setError('')}>{error}</Alert>}
      {q.error && <Alert severity="error" sx={ERR_SX}>{errorText(q.error)}</Alert>}
      {!q.isLoading && !q.error && rows.length === 0 && (
        <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('requirements.frs.none')}</Typography>)}

      {rows.map((row) => (
        <Box key={row.br_function_requirement_id} sx={(th) => ({ display: 'flex', flexDirection: 'column', gap: 1, p: 1.5,
          borderRadius: '14px', bgcolor: th.vars.palette.background.subtle, minWidth: 0 })}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', minWidth: 0 }}>
            <Link component={RouterLink} to={links.fr(projectId, row.fr_id)} underline="hover"><Code>{row.fr_number}</Code></Link>
            <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600, flex: '1 1 140px', minWidth: 0 }} title={row.fr_name}>
              {row.fr_name}</Typography>
            {row.fr_type_code && <Tag tone="navy" size="lg">{typeLabel(row.fr_type_code)}</Tag>}
            {!disabled && (
              <Box sx={{ display: 'inline-flex' }}>
                <IconButton size="small" aria-label={t('requirements.frs.editNote')} title={t('requirements.frs.editNote')}
                  disabled={busy} onClick={() => { setError(''); setEditing(row); }}><EditRounded sx={{ fontSize: 16 }} /></IconButton>
                <IconButton size="small" aria-label={t('requirements.frs.unlink')} title={t('requirements.frs.unlink')}
                  disabled={busy} onClick={() => { setError(''); setRemoving(row); }}><CloseRounded sx={{ fontSize: 17 }} /></IconButton>
              </Box>)}
          </Box>
          {systemsOn && systemLine(row)}
          {row.coverage_note && (
            <Typography sx={{ fontSize: 12.5, color: 'text.secondary', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
              {row.coverage_note}</Typography>)}
        </Box>
      ))}

      {linking && (
        <PickDialog open title={t('requirements.frs.linkTitle')} optionLabel={t('requirements.frs.pick')}
          options={linkOptions} getOptionLabel={(f) => `${f.fr_number} ${f.fr_name}`} submitLabel={t('requirements.frs.linkSubmit')}
          emptyHint={<Alert severity="info">{t('requirements.frs.noneToLink')}</Alert>}
          extra={<NoteField value={note} onChange={setNote} />}
          onSubmit={(picked) => frApi.linkToBr(brId, { fr_id: picked.fr_id, coverage_note: note.trim() || null })}
          onDone={(res) => { refresh(); took(res); onNotice?.(t('requirements.frs.linked', { fr: res?.fr_number ?? '' })); }}
          onClose={() => setLinking(false)} />)}
      {creating && (
        <NewFrDialog projectId={projectId} br={br} apps={appsQ.data} brSystems={brSystems} systemsOn={systemsOn}
          onClose={() => setCreating(false)}
          onDone={(fr) => { refresh(); took(fr); onNotice?.(t('requirements.frs.created', { fr: fr?.fr_number ?? '' })); }} />)}
      {editing && (
        <EditNoteDialog row={editing} onClose={() => setEditing(null)} onDone={refresh}
          onStale={() => { refresh(); setError(t('requirements.frs.stale')); }}
          save={(row, value) => frApi.editBrLink(brId, row.br_function_requirement_id,
            { row_version: row.row_version, coverage_note: value })} />)}
      <ConfirmDialog open={Boolean(removing)} title={t('requirements.frs.unlinkTitle')}
        body={removing ? t('requirements.frs.unlinkBody', { fr: `${removing.fr_number} ${removing.fr_name}`, br: br.br_number }) : ''}
        confirmLabel={t('requirements.frs.unlink')} busy={unlink.isPending}
        onClose={() => setRemoving(null)} onConfirm={() => unlink.mutate(removing)} />
    </Box>
  );
}
