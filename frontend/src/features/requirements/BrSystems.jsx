import { useMemo, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, Link,
  Stack, TextField, Typography } from '@mui/material';
import AddRounded from '@mui/icons-material/AddRounded';
import CloseRounded from '@mui/icons-material/CloseRounded';
import EditRounded from '@mui/icons-material/EditRounded';
import { errorText, isStale } from '../../api/client';
import { appApi, brApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { refreshScope } from '../../app/refreshScope';
import { useCodes } from '../../app/useCodes';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { Code, SectionLabel } from '../../components/kit';
import { t } from '../../i18n/t';
import { PickDialog, SimpleSelect } from '../processes/chartKit';
import { FitTag, NOT_JUDGED, NOT_USED, systemLabel } from './reqKit';

const REASON_MAX = 4000;
const ERR_SX = { whiteSpace: 'pre-wrap' };

/** The verdict and its reason; the server asks for a reason only when the system is not used (UF-4). */
function VerdictFields({ projectId, value, onChange }) {
  const { codes, options } = useCodes(projectId, 'BR_SYSTEM_FIT');
  const notUsed = codes.find((c) => c.code === value.fit_code)?.behaviour_code === NOT_USED;
  return (
    <>
      <SimpleSelect id="brsys-fit" label={t('requirements.systems.verdict')} value={value.fit_code}
        onChange={(fit_code) => onChange({ ...value, fit_code })} options={options(value.fit_code).map((c) => ({ value: c.code, label: c.label }))} />
      <TextField id="brsys-reason" label={t('requirements.systems.reason')} required={notUsed} multiline minRows={2} fullWidth
        helperText={notUsed ? t('requirements.systems.reasonNeeded') : undefined} value={value.fit_reason}
        onChange={(e) => onChange({ ...value, fit_reason: e.target.value })} slotProps={{ htmlInput: { maxLength: REASON_MAX } }} />
    </>
  );
}

const complete = (codes, v) => Boolean(v.fit_code)
  && (codes.find((c) => c.code === v.fit_code)?.behaviour_code !== NOT_USED || Boolean(v.fit_reason.trim()));

function VerdictDialog({ projectId, br, row, onClose, onDone, onStale }) {
  const [v, setV] = useState({ fit_code: row.fit_code, fit_reason: row.fit_reason ?? '' });
  const [error, setError] = useState('');
  const { codes } = useCodes(projectId, 'BR_SYSTEM_FIT');
  const m = useMutation({
    mutationFn: () => brApi.updateSystem(br.br_id, row.br_application_id,
      { row_version: row.row_version, fit_code: v.fit_code, fit_reason: v.fit_reason.trim() || null }),
    onSuccess: (res) => { onDone(res); onClose(); },
    onError: (err) => { if (isStale(err)) { onStale(); onClose(); } else setError(errorText(err, t('common.saveFailed'))); },
  });
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('requirements.systems.editTitle', { system: systemLabel(row) })}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={ERR_SX}>{error}</Alert>}
        <Stack spacing={2} sx={{ mt: 1 }}><VerdictFields projectId={projectId} value={v} onChange={setV} /></Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('common.cancel')}</Button>
        <Button variant="contained" disabled={m.isPending || !complete(codes, v)}
          onClick={() => { setError(''); m.mutate(); }}>{t('common.save')}</Button>
      </DialogActions>
    </Dialog>
  );
}

/**
 * The systems one requirement names, each with a verdict and a reason (UF-3, UF-4), or "no system needed". Every action
 * saves at once, as FR links do. `onBr` receives the requirement after its own flag changed; `onWarnings` the FRs a
 * change left on a system their requirements do not use.
 */
export function BrSystems({ projectId, br, disabled, onWarnings, onBr, bare = false }) {
  const qc = useQueryClient();
  const { codes } = useCodes(projectId, 'BR_SYSTEM_FIT');
  const start = codes.find((c) => c.behaviour_code === NOT_JUDGED)?.code ?? '';
  const q = useQuery({ queryKey: keys.brSystems(br.br_id), queryFn: () => brApi.systems(br.br_id) });
  const rows = useMemo(() => q.data ?? [], [q.data]);
  const [adding, setAdding] = useState(null);           // the verdict fields of the system being added
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [error, setError] = useState('');
  const appsQ = useQuery({ queryKey: keys.applications(projectId), queryFn: () => appApi.list(projectId), enabled: Boolean(adding) });
  const named = new Set(rows.map((r) => r.application_id));
  const options = (appsQ.data ?? []).filter((a) => a.is_active && !named.has(a.application_id));

  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.appLinks() });                 // this list and the system's own page
    qc.invalidateQueries({ queryKey: keys.applications(projectId) });    // the register's counts
    qc.invalidateQueries({ queryKey: keys.frTrace() });                  // each FR row's verdict on its system
    refreshScope(qc, projectId);
  };
  const done = (res) => { setError(''); refresh(); onWarnings?.(res?.warnings); };
  const stale = () => { refresh(); setError(t('requirements.systems.stale')); };
  const fail = (err) => { if (isStale(err)) stale(); else { refresh(); setError(errorText(err, t('common.saveFailed'))); } };
  const remove = useMutation({
    mutationFn: (row) => brApi.removeSystem(br.br_id, row.br_application_id, row.row_version),
    onSuccess: done, onError: fail, onSettled: () => setRemoving(null),
  });
  const none = useMutation({
    mutationFn: (value) => brApi.update(br.br_id, { row_version: br.row_version, no_system_needed: value }),
    onSuccess: (row) => { setError(''); onBr?.(row); refreshScope(qc, projectId); },
    onError: (err) => { qc.invalidateQueries({ queryKey: keys.br(br.br_id) }); fail(err); },
  });
  const busy = remove.isPending || none.isPending;

  return (
    <Box component="section" aria-label={t('requirements.systems.title')} sx={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
      {(!bare || !disabled) && <SectionLabel action={!disabled && (
        <Button size="small" variant="outlined" startIcon={<AddRounded />} disabled={busy || !start}
          onClick={() => { setError(''); setAdding({ fit_code: start, fit_reason: '' }); }}>{t('requirements.systems.add')}</Button>)}>
        {!bare && t('requirements.systems.title')}
      </SectionLabel>}
      {error && <Alert severity="error" sx={ERR_SX} onClose={() => setError('')}>{error}</Alert>}
      {q.error && <Alert severity="error" sx={ERR_SX}>{errorText(q.error)}</Alert>}
      {!q.isLoading && !q.error && rows.length === 0 && (
        <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>
          {t(br.no_system_needed ? 'requirements.systems.noneNeeded' : 'requirements.systems.none')}</Typography>)}
      {rows.map((row) => (
        <Box key={row.br_application_id} sx={(th) => ({ display: 'flex', flexDirection: 'column', gap: 0.5, px: 1.5, py: 1,
          borderRadius: '14px', bgcolor: th.vars.palette.background.subtle, minWidth: 0 })}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', minWidth: 0 }}>
            <Link component={RouterLink} to={links.application(projectId, row.application_id)} underline="hover"><Code>{row.application_code}</Code></Link>
            <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600, flex: '1 1 120px', minWidth: 0 }} title={row.application_name}>
              {row.application_name}</Typography>
            <FitTag projectId={projectId} behaviour={row.fit_behaviour} code={row.fit_code} />
            {!disabled && (
              <Box sx={{ display: 'inline-flex' }}>
                <IconButton size="small" disabled={busy} aria-label={t('requirements.systems.edit', { system: row.application_code })}
                  title={t('requirements.systems.edit', { system: row.application_code })}
                  onClick={() => { setError(''); setEditing(row); }}><EditRounded sx={{ fontSize: 16 }} /></IconButton>
                <IconButton size="small" disabled={busy} aria-label={t('requirements.systems.remove', { system: row.application_code })}
                  title={t('requirements.systems.remove', { system: row.application_code })}
                  onClick={() => { setError(''); setRemoving(row); }}><CloseRounded sx={{ fontSize: 17 }} /></IconButton>
              </Box>)}
          </Box>
          {row.fit_reason && (
            <Typography sx={{ fontSize: 12.5, color: 'text.secondary', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
              {row.fit_reason}</Typography>)}
        </Box>
      ))}
      {!disabled && (
        <FormControlLabel sx={{ ml: -0.75, '& .MuiFormControlLabel-label': { fontSize: 13.5 } }} label={t('requirements.systems.noSystem')}
          control={<Checkbox size="small" checked={Boolean(br.no_system_needed)} disabled={busy}
            onChange={(e) => { setError(''); none.mutate(e.target.checked); }} />} />)}

      {adding && (
        <PickDialog open title={t('requirements.systems.addTitle')} optionLabel={t('requirements.systems.pick')} options={options}
          getOptionLabel={systemLabel} submitLabel={t('requirements.systems.add')} canSubmit={complete(codes, adding)}
          emptyHint={!appsQ.isLoading && (
            <Alert severity="info">{t('requirements.systems.noSystems')}{' '}
              <Link component={RouterLink} to={links.applications(projectId)}>{t('requirements.systems.goSystems')}</Link></Alert>)}
          extra={<VerdictFields projectId={projectId} value={adding} onChange={setAdding} />}
          onSubmit={(picked) => brApi.addSystem(br.br_id, { application_id: picked.application_id, fit_code: adding.fit_code,
            fit_reason: adding.fit_reason.trim() || null })}
          onDone={done} onClose={() => setAdding(null)} />)}
      {editing && <VerdictDialog projectId={projectId} br={br} row={editing} onClose={() => setEditing(null)} onDone={done} onStale={stale} />}
      <ConfirmDialog open={Boolean(removing)} title={t('requirements.systems.removeTitle')}
        body={removing ? t('requirements.systems.removeBody', { br: br.br_number, system: systemLabel(removing) }) : ''}
        confirmLabel={t('requirements.systems.removeConfirm')} busy={remove.isPending}
        onClose={() => setRemoving(null)} onConfirm={() => remove.mutate(removing)} />
    </Box>
  );
}
