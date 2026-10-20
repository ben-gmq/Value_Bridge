import { useQuery } from '@tanstack/react-query';
import { Stack, Typography } from '@mui/material';
import { api } from '../../api/vb';
import { keys } from '../../app/links';
import { Card, Code, Status } from '../../components/kit';
import { fmtDateTime } from './baselineKit';
import { t } from '../../i18n/t';

// Slice 16 (spec §9): a baseline's archive files — state and name, never the file. A replacement (file_seq > 1)
// follows a failed weekly check (S5).
const TONE = { owed: 'neutral', failing: 'caution', written: 'ok', 'check failed': 'escalate' };

export function ArchiveFilesCard({ baselineId }) {
  const q = useQuery({ queryKey: keys.baselineArchive(baselineId), queryFn: () => api.baselineArchive(baselineId) });
  const rows = q.data ?? [];
  return (
    <Card title={t('archive.files.title')} bodySx={{ gap: 1 }}>
      {rows.length === 0 && <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>{t('archive.files.empty')}</Typography>}
      {rows.map((r) => (
        <Stack key={`${r.archive_part}-${r.file_seq}`} direction="row" useFlexGap sx={{ gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
          <Typography sx={{ fontSize: 13.5, fontWeight: 600, minWidth: 120 }}>
            {t(`archive.files.part.${r.archive_part}`)}{r.file_seq > 1 ? ` · ${t('archive.files.replacement', { n: r.file_seq })}` : ''}
          </Typography>
          <Status size="sm" tone={TONE[r.state]}>{t(`archive.files.state.${r.state}`)}</Status>
          {r.written_at && <Typography sx={{ fontSize: 12.5, color: 'brand.muted' }}>{t('archive.files.written', { date: fmtDateTime(r.written_at) })}</Typography>}
          {!r.written_at && r.attempt_count > 0 && (
            <Typography sx={{ fontSize: 12.5, color: 'brand.muted' }}>{t('archive.files.attempts', { n: r.attempt_count })}</Typography>)}
          {r.object_name && <Code tone="navy">{r.object_name}</Code>}
        </Stack>
      ))}
    </Card>
  );
}
