import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Button, FormControl, InputLabel, MenuItem, Select, Stack, Typography } from '@mui/material';
import { api } from '../../api/vb';
import { errorText } from '../../api/client';
import { keys } from '../../app/links';
import { useAuth } from '../../app/AuthContext';
import { useCanEdit } from '../../app/useCanEdit';
import { useCodes } from '../../app/useCodes';
import { Card, Status } from '../../components/kit';
import { fmtDate } from '../baselines/baselineKit';
import { t } from '../../i18n/t';

// Slice 16 (AR-8, AR-10, U2): the project's status and its two-year archiving clock. Closing is an editor's action;
// leaving a closed status is a platform admin's (the server refuses anyone else — this only hides the choice).
// Branches on the status's behaviour, never its code (law 5).
const plus2 = (d) => (d ? `${Number(d.slice(0, 4)) + 2}${d.slice(4)}` : '');

export function ProjectStatusCard({ projectId }) {
  const qc = useQueryClient();
  const { isAdmin } = useAuth();
  const canEdit = useCanEdit();
  const p = useQuery({ queryKey: keys.project(projectId), queryFn: () => api.project(projectId) });
  const { options, getLabel, codes } = useCodes(projectId, 'PROJECT_STATUS');
  const [pick, setPick] = useState('');
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const m = useMutation({ mutationFn: () => api.updateProject(projectId, { status_code: pick, row_version: p.data.row_version }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: keys.project(projectId) }); setPick(''); setError(''); setSaved(true); },
    onError: (err) => { setSaved(false); setError(errorText(err, t('common.saveFailed'))); } });
  if (!p.data) return null;
  const cur = p.data.status_code;
  const closed = p.data.status_behaviour === 'CLOSED';
  const choices = options(cur).filter((c) => !closed || isAdmin || c.behaviour_code === 'CLOSED');
  return (
    <Card title={t('archive.status.title')} bodySx={{ gap: 1.25 }}>
      <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>{t('archive.status.what')}</Typography>
      <Stack direction="row" useFlexGap sx={{ gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
        <Status tone={closed ? 'neutral' : 'ok'}>{cur ? getLabel(cur) : t('archive.status.open')}</Status>
        {closed && p.data.closed_on && (
          <Typography sx={{ fontSize: 13.5 }}>
            {t('archive.status.closedOn', { date: fmtDate(p.data.closed_on) })} · {t('archive.status.dueOn', { date: fmtDate(plus2(p.data.closed_on)) })}
          </Typography>)}
      </Stack>
      {canEdit && codes.length > 0 && (
        <Stack direction="row" useFlexGap sx={{ gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
          <FormControl size="small" sx={{ minWidth: 220 }}>
            <InputLabel id="project-status-label">{t('archive.status.label')}</InputLabel>
            <Select labelId="project-status-label" id="project-status" label={t('archive.status.label')}
              value={pick || cur || ''} onChange={(e) => { setPick(e.target.value); setSaved(false); }}>
              {choices.map((c) => <MenuItem key={c.code} value={c.code}>{c.label}</MenuItem>)}
            </Select>
          </FormControl>
          <Button variant="contained" disabled={!pick || pick === cur || m.isPending} onClick={() => m.mutate()}>
            {t('archive.status.save')}</Button>
          {saved && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('archive.status.saved')}</Typography>}
        </Stack>)}
      {closed && !isAdmin && canEdit && (
        <Typography sx={{ fontSize: 12.5, color: 'brand.muted' }}>{t('archive.status.reopenAdminOnly')}</Typography>)}
      {error && <Alert severity="error">{error}</Alert>}
    </Card>
  );
}
