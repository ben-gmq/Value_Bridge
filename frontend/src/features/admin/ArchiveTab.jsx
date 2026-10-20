import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, FormControl, InputLabel, MenuItem, Select, Stack, TextField, Typography } from '@mui/material';
import { DataGrid } from '@mui/x-data-grid';
import { api } from '../../api/vb';
import { errorText } from '../../api/client';
import { keys } from '../../app/links';
import { useAuth } from '../../app/AuthContext';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { Card, Status, Tile } from '../../components/kit';
import { fmtDate, fmtDateTime } from '../baselines/baselineKit';
import { t } from '../../i18n/t';

// Slice 16 (spec §9; AR-1, AR-5, AR-9, U5): what is due, whether four eyes is possible, the weekly check, and the
// archive / removal requests. Every action here only records a request or an approval: the removal itself is the
// owner-run purge script. The server checks four eyes, the codes, the 24 h and the independence rule (AR-13).
const STATE_TONE = { requested: 'caution', approved: 'caution', cancelled: 'neutral', executed: 'ok' };
const grid = { autoHeight: true, disableRowSelectionOnClick: true, sx: { bgcolor: 'background.paper', border: 0, borderRadius: 0 } };

function useAct(fn, onOk) {
  const qc = useQueryClient();
  const [error, setError] = useState('');
  const m = useMutation({ mutationFn: fn,
    onSuccess: (res) => {
      [keys.purgeRequests(), keys.archiveAdmin()].forEach((k) => qc.invalidateQueries({ queryKey: k }));
      setError(''); onOk?.(res);
    },
    onError: (err) => setError(errorText(err, t('common.saveFailed'))) });
  return { m, error, setError };
}

const codeOf = (r) => `${r.client_code}/${r.project_code}`;

// The one dialog for a request (ARCHIVE, DELETE, DELETE_ARCHIVE) and for an approval: a reason (requests only) and the
// <client_code>/<project_code> typed again, compared by the server.
function RequestDialog({ open, kind, target, approving, onClose, notify }) {
  const [reason, setReason] = useState('');
  const [confirm, setConfirm] = useState('');
  const [projectId, setProjectId] = useState('');
  const projects = useQuery({ queryKey: ['projects'], queryFn: api.projects, enabled: open && kind === 'DELETE' && !target });
  const clients = useQuery({ queryKey: ['clients'], queryFn: api.clients, enabled: open && kind === 'DELETE' && !target });
  const picked = (projects.data ?? []).find((p) => p.project_id === projectId);
  const pickedCode = picked ? `${(clients.data ?? []).find((c) => c.client_id === picked.client_id)?.client_code ?? ''}/${picked.project_code}` : '';
  const code = target ? codeOf(target) : pickedCode;
  const close = () => { setReason(''); setConfirm(''); setProjectId(''); a.setError(''); onClose(); };
  const a = useAct(() => {
    if (approving) return api.approvePurge(target.project_purge_id, { row_version: target.row_version, confirm_text: confirm });
    if (kind === 'DELETE_ARCHIVE') return api.requestDeleteArchive(target.project_purge_id, { reason, confirm_text: confirm });
    return api.requestPurge(target ? target.project_id : projectId, { purge_kind: kind, reason, confirm_text: confirm });
  }, () => { notify(t(approving ? 'archive.done.approved' : 'archive.done.requested')); close(); });
  const title = approving ? t('archive.dialog.approve.title', { kind: t(`archive.kind.${target?.purge_kind}`), code })
    : t('archive.dialog.request.title', { kind: t(`archive.kind.${kind}`) });
  const body = approving ? t('archive.dialog.approve.body')
    : t(kind === 'DELETE_ARCHIVE' ? 'archive.dialog.deleteArchive.body' : 'archive.dialog.request.body');
  return (
    <ConfirmDialog open={open} title={title} body={body} busy={a.m.isPending || !confirm || (!approving && !reason)}
      confirmLabel={t(approving ? 'archive.dialog.approveSubmit' : 'archive.dialog.submit')} onConfirm={() => a.m.mutate()}
      onClose={close}>
      <Stack spacing={2}>
        {a.error && <Alert severity="error">{a.error}</Alert>}
        {kind === 'DELETE' && !target && (
          <FormControl size="small" fullWidth>
            <InputLabel id="purge-project-label">{t('archive.dialog.project')}</InputLabel>
            <Select labelId="purge-project-label" id="purge-project" label={t('archive.dialog.project')} value={projectId}
              onChange={(e) => setProjectId(e.target.value)}>
              {(projects.data ?? []).map((p) => <MenuItem key={p.project_id} value={p.project_id}>{p.project_code} · {p.project_name}</MenuItem>)}
            </Select>
          </FormControl>)}
        {!approving && (
          <TextField label={t('archive.dialog.reason')} value={reason} onChange={(e) => setReason(e.target.value)}
            multiline minRows={2} size="small" fullWidth slotProps={{ htmlInput: { maxLength: 2000 } }} />)}
        <TextField label={t('archive.dialog.confirm', { code: code || '…' })} value={confirm}
          onChange={(e) => setConfirm(e.target.value)} size="small" fullWidth slotProps={{ htmlInput: { maxLength: 80 } }} />
      </Stack>
    </ConfirmDialog>
  );
}

function Warnings({ s }) {
  const out = [];
  if (!s.four_eyes_possible) out.push(['error', t('archive.warn.fourEyes')]);
  if (!s.weekly_check_last_run) out.push(['warning', t('archive.warn.never')]);
  else if (s.weekly_check_stale) out.push(['warning', t('archive.warn.stale')]);
  if (s.weekly_check_needs_attention) out.push(['warning', t('archive.warn.attention')]);
  if (s.archive_failing > 0) out.push(['warning', t('archive.warn.failing', { n: s.archive_failing })]);
  return out.map(([sev, msg]) => <Alert key={msg} severity={sev}>{msg}</Alert>);
}

export default function ArchiveTab({ notify }) {
  const admin = useQuery({ queryKey: keys.archiveAdmin(), queryFn: api.archiveAdmin });
  const reqs = useQuery({ queryKey: keys.purgeRequests(), queryFn: api.purgeRequests });
  const myId = useAuth().me?.user?.app_user_id;
  const [dialog, setDialog] = useState(null);       // { kind, target, approving }
  const [cancelling, setCancelling] = useState(null);
  const cancel = useAct((r) => api.cancelPurge(r.project_purge_id, { row_version: r.row_version }),
    () => { notify(t('archive.done.cancelled')); setCancelling(null); });
  const s = admin.data;
  if (admin.error) return <Alert severity="error" sx={{ mt: 2 }}>{errorText(admin.error, t('archive.loadFailed'))}</Alert>;
  if (!s) return null;
  return (
    <Stack spacing={2} sx={{ mt: 2 }}>
      <Warnings s={s} />
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 200px), 1fr))' }}>
        <Tile label={t('archive.tile.admins')} value={s.live_platform_admins} tone={s.four_eyes_possible ? undefined : 'escalate'} />
        <Tile label={t('archive.tile.owed')} value={s.archive_owed} />
        <Tile label={t('archive.tile.failing')} value={s.archive_failing} tone={s.archive_failing ? 'caution' : undefined} />
        <Tile label={t('archive.tile.lastCheck')} value={s.weekly_check_last_run ? fmtDate(s.weekly_check_last_run) : t('archive.tile.never')}
          tone={s.weekly_check_stale ? 'caution' : undefined} />
      </Box>
      <Card title={t('archive.due.title')} bodySx={{ px: 0, pb: 0, pt: 0.5 }}>
        {s.due.length === 0 ? <Typography sx={{ px: 2.5, pb: 2, fontSize: 13.5, color: 'text.secondary' }}>{t('archive.due.empty')}</Typography> : (
          <DataGrid {...grid} rows={s.due} getRowId={(r) => r.project_id}
            columns={[{ field: 'client_code', headerName: t('archive.due.client'), width: 140 },
              { field: 'project_code', headerName: t('archive.due.project'), flex: 1 },
              { field: 'closed_on', headerName: t('archive.due.closedOn'), width: 140, valueFormatter: (v) => fmtDate(v) },
              { field: 'due_on', headerName: t('archive.due.dueOn'), width: 140, valueFormatter: (v) => fmtDate(v) },
              { field: 'actions', headerName: '', width: 190, sortable: false,
                renderCell: ({ row }) => (row.request_open ? <Status size="sm" tone="caution">{t('archive.due.requestOpen')}</Status> : (
                  <Button size="small" disabled={!s.four_eyes_possible} onClick={() => setDialog({ kind: 'ARCHIVE', target: row })}>
                    {t('archive.due.request')}</Button>)) }]} />)}
      </Card>
      <Card title={t('archive.requests.title')} bodySx={{ px: 0, pb: 0, pt: 0.5 }}
        action={<Button variant="outlined" color="warning" size="small" disabled={!s.four_eyes_possible}
          onClick={() => setDialog({ kind: 'DELETE' })}>{t('archive.requests.new')}</Button>}>
        {(reqs.data ?? []).length === 0 ? <Typography sx={{ px: 2.5, pb: 2, fontSize: 13.5, color: 'text.secondary' }}>{t('archive.requests.empty')}</Typography> : (
          <DataGrid {...grid} rows={reqs.data} getRowId={(r) => r.project_purge_id}
            columns={[{ field: 'project_purge_id', headerName: t('archive.col.id'), width: 70 },
              { field: 'purge_kind', headerName: t('archive.col.kind'), width: 140, valueFormatter: (v) => t(`archive.kind.${v}`) },
              { field: 'project_code', headerName: t('archive.col.project'), flex: 1, minWidth: 140, valueGetter: (_, r) => codeOf(r) },
              { field: 'state', headerName: t('archive.col.state'), width: 220,
                renderCell: ({ row }) => <Status size="sm" tone={STATE_TONE[row.state]}>{t(`archive.state.${row.state}`)}</Status> },
              { field: 'runnable_from', headerName: t('archive.col.runnableFrom'), width: 170, valueFormatter: (v) => fmtDateTime(v) },
              { field: 'backups_age_out_on', headerName: t('archive.col.backups'), width: 150, valueFormatter: (v) => fmtDate(v) },
              { field: 'actions', headerName: '', width: 260, sortable: false,
                renderCell: ({ row }) => (
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center', height: '100%' }}>
                    {/* the requester never approves their own request (four eyes) — the server refuses it too */}
                    {row.state === 'requested' && row.requested_by_user_id !== myId && (
                      <Button size="small" onClick={() => setDialog({ target: row, approving: true })}>{t('archive.approve')}</Button>)}
                    {['requested', 'approved'].includes(row.state) && (
                      <Button size="small" color="warning" onClick={() => setCancelling(row)}>{t('archive.cancel')}</Button>)}
                    {row.state === 'executed' && row.purge_kind === 'ARCHIVE' && !(reqs.data ?? []).some(
                      (x) => x.archive_purge_id === row.project_purge_id && x.state !== 'cancelled') && (
                      <Button size="small" color="warning" onClick={() => setDialog({ kind: 'DELETE_ARCHIVE', target: row })}>
                        {t('archive.deleteArchive')}</Button>)}
                  </Stack>) }]} />)}
      </Card>
      {dialog && <RequestDialog open kind={dialog.kind} target={dialog.target} approving={dialog.approving}
        onClose={() => setDialog(null)} notify={notify} />}
      <ConfirmDialog open={Boolean(cancelling)} title={t('archive.cancel.title')}
        body={cancelling ? t('archive.cancel.body', { kind: t(`archive.kind.${cancelling.purge_kind}`), code: codeOf(cancelling) }) : ''}
        confirmLabel={t('archive.cancel.confirm')} busy={cancel.m.isPending} onConfirm={() => cancel.m.mutate(cancelling)}
        onClose={() => setCancelling(null)}>
        {cancel.error && <Alert severity="error">{cancel.error}</Alert>}
      </ConfirmDialog>
    </Stack>
  );
}
