import { Link as RouterLink } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Alert, Box, Link, Typography } from '@mui/material';
import { errorText } from '../../api/client';
import { frApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { Card, Tag } from '../../components/kit';
import { t } from '../../i18n/t';
import { MONO } from '../../theme/theme';
import { FitTag } from '../requirements/reqKit';
import { INTERFACE } from './frKit';

function Line({ k, children }) {
  return (
    <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5 }}>
      <Typography sx={{ width: 76, flexShrink: 0, fontSize: 13, color: 'brand.muted', pt: '3px' }}>{k}</Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, minWidth: 0 }}>{children}</Box>
    </Box>
  );
}

const none = <Typography sx={{ fontSize: 13, color: 'text.secondary', pt: '3px' }}>—</Typography>;

/**
 * Where an FR traces to (mockup 06's Traceability card): the business functions of its requirements (the same links
 * FrBrsCard edits), its one system (UF-3), and what each requirement decided about that system.
 */
export function FrTraceCard({ projectId, fr, system }) {
  const brsQ = useQuery({ queryKey: keys.frBrs(fr.fr_id), queryFn: () => frApi.brs(fr.fr_id) });
  const brs = brsQ.data ?? [];
  const steps = [...new Set(brs.map((b) => b.hier_code))];
  const tagLink = (to, tone, label) => (
    <Link component={RouterLink} to={to} underline="none"><Tag tone={tone} sx={{ cursor: 'pointer' }}>{label}</Tag></Link>
  );
  return (
    <Card title={t('frs.trace.title')} bodySx={{ gap: 1 }}>
      {brsQ.error && <Alert severity="error">{errorText(brsQ.error)}</Alert>}
      <Line k={t('frs.trace.bfc')}>
        {steps.length ? steps.map((c) => <Tag key={c} tone="purple" sx={{ fontFamily: MONO }}>{c}</Tag>) : none}
      </Line>
      {fr.fr_type_behaviour === INTERFACE ? (
        <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('frs.interfaceSystem')}</Typography>
      ) : (
        <Line k={t('frs.system')}>
          {fr.application_id ? tagLink(links.application(projectId, fr.application_id), 'teal',
            system ? system.application_name : t('frs.loading')) : none}
        </Line>)}
      {fr.application_id && brs.length > 0 && (
        <Line k={t('frs.trace.verdict')}>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75 }}>
            {brs.map((b) => (
              <Box key={b.br_function_requirement_id} sx={{ display: 'flex', gap: 0.75, alignItems: 'center' }}>
                {tagLink(links.requirement(projectId, b.br_id), 'purple', b.br_number)}
                {b.system_fit ? <FitTag projectId={projectId} behaviour={b.system_fit} />
                  : <Tag tone="caution">{t('frs.trace.notListed')}</Tag>}
              </Box>))}
          </Box>
        </Line>)}
    </Card>
  );
}
