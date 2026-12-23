import { Link as RouterLink } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Alert, Box, Link, Stack, Typography } from '@mui/material';
import { errorText } from '../../api/client';
import { reportApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { useCodes } from '../../app/useCodes';
import { Card, Code, ListRow, Tag } from '../../components/kit';
import { t } from '../../i18n/t';
import { Generated, Loading, Off, Printable } from './reportKit';

// Traceability (spec §3.1, function 68): one row per step × BR × linked FR, grouped by FR type. Sharing a
// system does not trace an FR (D-52): it sits in the untraced list. A part whose component is off is null (A1).
function FrCell({ projectId, r }) {
  return (
    <Link component={RouterLink} to={links.fr(projectId, r.fr_id)} underline="hover"
      sx={{ display: 'flex', gap: 1, alignItems: 'center', minWidth: 0, color: 'inherit' }}>
      <Code>{r.fr_number}</Code><Typography noWrap sx={{ fontSize: 13.5 }}>{r.fr_name}</Typography>
    </Link>
  );
}

const FIT_TONE = { FIT: 'ok', GAP: 'caution', NOT_USED: 'escalate', NOT_JUDGED: 'neutral' };

// The FR's system and this BR's verdict on it; `traced` false (the untraced list) has no BR to judge it.
function SystemCell({ projectId, r, on, traced }) {
  if (!on) return null;                                                                // APPLICATION off (A1)
  if (!r.system) {
    return (
      <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
        {t(r.is_interface ? 'reports.trace.isInterface' : 'reports.trace.noSystem')}</Typography>);
  }
  return (
    <Stack direction="row" useFlexGap sx={{ gap: 0.75, alignItems: 'center', flexWrap: 'wrap', minWidth: 0 }}>
      <Link component={RouterLink} to={links.application(projectId, r.system.application_id)} underline="hover"
        sx={{ color: 'inherit', display: 'inline-flex', gap: 0.75, alignItems: 'center', minWidth: 0 }}>
        <Tag tone="navy">{r.system.application_code}</Tag>
        <Typography noWrap sx={{ fontSize: 13 }}>{r.system.application_name}</Typography>
      </Link>
      {traced && (r.system_fit
        ? <Tag tone={FIT_TONE[r.system_fit]}>{t(`reports.trace.fit.${r.system_fit}`)}</Tag>
        : <Tag tone="caution">{t('reports.trace.notThisBr')}</Tag>)}
    </Stack>
  );
}

function StepAndBr({ projectId, r }) {
  return (
    <>
      <Box sx={{ display: 'flex', gap: 1, minWidth: 0 }}>
        <Code tone="muted">{r.hier_code}</Code><Typography noWrap sx={{ fontSize: 13.5 }}>{r.step_name}</Typography>
      </Box>
      <Link component={RouterLink} to={links.requirement(projectId, r.br_id)} underline="hover"
        sx={{ display: 'flex', gap: 1, minWidth: 0, color: 'inherit' }}>
        <Code tone="purple">{r.br_number}</Code>
        <Typography noWrap sx={{ fontSize: 13.5 }}>{r.br_statement}</Typography>
      </Link>
    </>
  );
}

const GRID = { display: 'grid', gap: 1.5, alignItems: 'center',
  gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'minmax(0,1.1fr) minmax(0,1.6fr) minmax(0,1.3fr) minmax(0,1.4fr) 120px' } };

function Header() {
  return (
    <Box sx={{ ...GRID, display: { xs: 'none', md: 'grid' }, px: 1.5, pb: 0.5 }}>
      {['step', 'br', 'fr', 'system'].map((k) => (
        <Typography key={k} sx={{ fontSize: 12, fontWeight: 600, color: 'text.secondary' }}>{t(`reports.trace.${k}`)}</Typography>
      ))}
      <span />
    </Box>
  );
}

function Row({ projectId, r, getStatus, on }) {
  return (
    <ListRow sx={GRID}>
      <StepAndBr projectId={projectId} r={r} />
      <FrCell projectId={projectId} r={r} />
      <Box sx={{ minWidth: 0 }}><SystemCell projectId={projectId} r={r} on={on} traced /></Box>
      <Tag tone="neutral">{getStatus(r.fulfilment_status_code)}</Tag>
    </ListRow>
  );
}

export function Traceability({ projectId }) {
  const q = useQuery({ queryKey: keys.traceability(projectId), queryFn: () => reportApi.traceability(projectId) });
  const { getLabel: getStatus } = useCodes(projectId, 'FR_FULFILMENT_STATUS');
  if (q.error) return <Alert severity="error">{errorText(q.error)}</Alert>;
  const d = q.data;
  if (!d) return <Loading />;
  if (d.groups === null) return <><Generated at={d.generated_at} /><Off projectId={projectId} component="FUNCTION_REQUIREMENT" /></>;
  const on = d.no_system_needed !== null;
  return (
    <Printable projectId={projectId} report="traceability" query={q} data={d}>
      <Stack sx={{ gap: 2 }}>
        <Box>
          <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>{t('reports.trace.intro')}</Typography>
        </Box>
        {d.groups.length === 0 && <Alert severity="info">{t('reports.trace.empty')}</Alert>}
        {d.groups.map((g) => (
          <Card key={g.fr_type_code} title={g.fr_type_label}
            action={<Tag tone="neutral">{t('reports.trace.rows', { n: g.rows.length })}</Tag>} bodySx={{ gap: 0.5 }}>
            <Header />
            {g.rows.map((r) => (
              <Row key={`${r.br_id}-${r.fr_id}`} projectId={projectId} r={r} getStatus={getStatus} on={on} />
            ))}
          </Card>
        ))}
        <Card title={t('reports.trace.untraced')} bodySx={{ gap: 0.5 }}
          action={d.untraced.length > 0 && <Tag tone="caution">{t('reports.trace.rows', { n: d.untraced.length })}</Tag>}>
          <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mb: 0.5 }}>{t('reports.trace.untracedNote')}</Typography>
          {d.untraced.length === 0 && <Typography sx={{ fontSize: 13.5 }}>{t('reports.trace.untracedEmpty')}</Typography>}
          {d.untraced.map((r) => (
            <ListRow key={r.fr_id} sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
              <Box sx={{ flex: '1 1 240px', minWidth: 0 }}><FrCell projectId={projectId} r={r} /></Box>
              <Box sx={{ flex: '1 1 240px', minWidth: 0 }}><SystemCell projectId={projectId} r={r} on={on} /></Box>
              <Tag tone="neutral">{getStatus(r.fulfilment_status_code)}</Tag>
            </ListRow>
          ))}
        </Card>
        <Card title={t('reports.trace.without')} bodySx={{ gap: 0.5 }}>
          {!on ? <Off projectId={projectId} component="APPLICATION" /> : <>
            <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mb: 0.5 }}>{t('reports.trace.withoutNote')}</Typography>
            {d.no_system_needed.length === 0
              && <Typography sx={{ fontSize: 13.5 }}>{t('reports.trace.withoutEmpty')}</Typography>}
            {d.no_system_needed.map((r) => (
              <ListRow key={r.br_id} sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                <StepAndBr projectId={projectId} r={r} />
              </ListRow>
            ))}
          </>}
        </Card>
      </Stack>
    </Printable>
  );
}
