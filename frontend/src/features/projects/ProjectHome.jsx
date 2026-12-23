import { useState } from 'react';
import { Link as RouterLink, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Box, Button, Link, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { api } from '../../api/vb';
import { errorText } from '../../api/client';
import { baselineApi, scopeSummaryApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { isHidden } from '../../app/launchScope';
import { useComponents } from '../../app/useComponents';
import { Card, Code, LevelBadge, ListRow, Segmented, Tag, Tile } from '../../components/kit';
import { Page } from '../../components/Page';
import { t } from '../../i18n/t';
import { MONO } from '../../theme/theme';
import { AgreedChip, StatusChip, fmtDate } from '../baselines/baselineKit';

const pct = (n, of) => (of ? Math.round((n / of) * 100) : 0);
const days = (d) => (Number.isInteger(d) ? String(d) : d.toFixed(1));
const CHANGES = ['ADDED', 'CHANGED', 'REMOVED', 'MOVED'];

/** A thin bar for a share, in the semantic "ok" colour (mockup's reach column). */
function Bar({ value }) {
  return (
    <Box aria-hidden sx={(th) => ({ height: 6, borderRadius: 3, bgcolor: th.vars.palette.background.subtle, overflow: 'hidden', minWidth: 48 })}>
      <Box sx={(th) => ({ height: '100%', width: `${value}%`, bgcolor: th.vars.palette.status.ok })} />
    </Box>
  );
}

/** Requirement coverage per level-1 area — the mockup's "Requirements by workstream", from live rows. */
function AreaTable({ s }) {
  const num = { fontFamily: 'monospace', fontVariantNumeric: 'tabular-nums' };
  const row = (r, total) => {
    const reach = pct(r.with_fr, r.brs);
    return (
      <TableRow key={r.hier_code ?? 'total'} sx={total ? (th) => ({ '& td': { fontWeight: 700, borderTop: `1px solid ${th.vars.palette.divider}` } }) : undefined}>
        <TableCell>
          {total ? t('home.total') : (
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'baseline' }}>
              <Code tone="muted" sx={{ fontSize: 12 }}>{r.hier_code}</Code>
              <Typography component="span" sx={{ fontSize: 14, fontWeight: 600 }}>{r.name}</Typography>
            </Box>)}
        </TableCell>
        <TableCell align="right" sx={num}>{r.processes}</TableCell>
        <TableCell align="right" sx={num}>{r.brs}</TableCell>
        <TableCell align="right" sx={num}>{r.confirmed}</TableCell>
        <TableCell align="right" sx={num}>{r.frs}</TableCell>
        <TableCell sx={{ width: 130 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Box sx={{ flexGrow: 1 }}><Bar value={reach} /></Box>
            <Box component="span" sx={{ ...num, fontSize: 13, minWidth: 36, textAlign: 'right' }}>{reach}%</Box>
          </Box>
        </TableCell>
        {!isHidden('EFFORT') && <TableCell align="right" sx={num}>{days(r.effort_days)}</TableCell>}
      </TableRow>
    );
  };
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <Table size="small" sx={{ '& th': { fontSize: 12, fontWeight: 600, color: 'text.secondary', whiteSpace: 'nowrap' },
        '& td': { fontSize: 13.5, borderBottom: 0, py: 1.1 }, '& td, & th': { px: 1 }, '& td:first-of-type, & th:first-of-type': { pl: 0 },
        '& td:last-of-type, & th:last-of-type': { pr: 0 } }}>
        <TableHead><TableRow>
          <TableCell>{t('home.col.area')}</TableCell>
          <TableCell align="right">{t('home.col.processes')}</TableCell>
          <TableCell align="right">{t('home.col.brs')}</TableCell>
          <TableCell align="right">{t('home.col.confirmed')}</TableCell>
          <TableCell align="right">{t('home.col.frs')}</TableCell>
          <TableCell>{t('home.col.reach')}</TableCell>
          {!isHidden('EFFORT') && <TableCell align="right">{t('home.col.effort')}</TableCell>}
        </TableRow></TableHead>
        <TableBody>
          {s.areas.map((r) => row(r, false))}
          {s.areas.length > 1 && row({ ...s.totals, frs: s.totals.frs_traced, effort_days: s.totals.traced_effort_days }, true)}
        </TableBody>
      </Table>
    </Box>
  );
}

/** One line of "Needs attention": a count and the screen where it is put right. */
function Attention({ to, label, n, tone }) {
  return (
    <Box sx={{ display: 'flex', gap: 1, alignItems: 'baseline', minWidth: 0 }}>
      <Box component="span" sx={(th) => ({ fontFamily: MONO, fontSize: 14, fontWeight: 600, minWidth: 28, textAlign: 'right', flex: 'none',
        color: n > 0 ? th.vars.palette.status[tone] : th.vars.palette.text.disabled })}>{n}</Box>
      <Link component={RouterLink} to={to} underline="hover" color="inherit" sx={{ fontSize: 13, minWidth: 0 }}>{label}</Link>
    </Box>
  );
}

// The project dashboard (UF-1): eight equal panels — what the scope holds, and what needs attention — then coverage by
// business area, and the baselines with what changed since the latest. Every number is the server's.
export default function ProjectHome() {
  const { projectId } = useParams();
  const { isOn } = useComponents(projectId);
  const q = useQuery({ queryKey: keys.project(projectId), queryFn: () => api.project(projectId) });
  // counted again on every visit: many screens change these figures, and Back leads here
  const sq = useQuery({ queryKey: keys.scopeSummary(projectId), queryFn: () => scopeSummaryApi.get(projectId), staleTime: 0 });
  const bl = useQuery({ queryKey: keys.baselines(projectId), queryFn: () => baselineApi.list(projectId) });
  const latest = bl.data?.[0];
  const dq = useQuery({ queryKey: keys.baselineDiff(projectId, latest?.baseline_id, 'live', false),   // sara M4
    queryFn: () => baselineApi.diff(projectId, latest.baseline_id, 'live'), enabled: Boolean(latest), staleTime: 60_000 });
  const [areaCode, setAreaCode] = useState('ALL');           // S11: the mockup's workstream switch
  const p = q.data;
  const s = sq.data;
  // S11: an area picked → the area's own row feeds the panels counted per area; the rest say "whole project"
  const area = s && areaCode !== 'ALL' ? s.areas.find((a) => a.hier_code === areaCode) : null;
  const v = area ?? s?.totals;
  const frsOn = isOn('FUNCTION_REQUIREMENT');
  const systemsOn = isOn('APPLICATION');
  const whole = area ? t('home.wholeProject') : null;
  const toFinish = s ? s.totals.entities_without_fields + s.totals.entities_keys_only : 0;
  // a panel whose component is off keeps its place and says so
  const panel = (on, label, to, value, note) => (on
    ? <Tile component={RouterLink} to={to} label={label} value={value} note={note} />
    : <Tile label={label} value="—" note={t('home.notUsed')} />);
  const today = fmtDate(new Date().toISOString());
  const error = (q.error || sq.error) && errorText(q.error || sq.error);

  return (
    <Page title={p ? p.project_name : t('project.fallbackTitle')} error={error}
      eyebrow={p && <Code tone="muted">{p.project_code}</Code>}
      subtitle={s && t(s.areas.length === 1 ? 'home.subtitleOne' : 'home.subtitle', { n: s.areas.length, date: today })}
      actions={(
        <>
          <Button variant="outlined" component={RouterLink} to={links.processes(projectId)}>{t('nav.processes')}</Button>
          <Button variant="contained" component={RouterLink} to={links.baselines(projectId)}>{t('settings.home.open')}</Button>
        </>)}>
      {s && (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {s.areas.length > 1 && (
            <Segmented size="sm" label={t('home.areaFilter')} value={areaCode} onChange={setAreaCode}
              options={[{ value: 'ALL', label: t('home.allAreas') },
                ...s.areas.map((a) => ({ value: a.hier_code, label: a.name }))]} />)}
          <Box sx={{ display: 'grid', gap: 2, gridAutoRows: { sm: '1fr' },
            gridTemplateColumns: { xs: 'minmax(0,1fr)', sm: 'repeat(2, minmax(0,1fr))', lg: 'repeat(4, minmax(0,1fr))' } }}>
            <Tile component={RouterLink} to={links.processes(projectId)} label={t('nav.functions')}>
              <Box component="span" sx={{ display: 'flex', flexDirection: 'column', gap: 0.25, pt: 0.5 }}>
                {v.levels.map((n, i) => (
                  <Box key={i} component="span" sx={{ display: 'flex', alignItems: 'center', gap: 1, fontSize: 13 }}>
                    <LevelBadge level={i + 1} label={t('home.level', { n: i + 1 })} />
                    <Box component="span" aria-hidden sx={{ flexGrow: 1, color: 'text.secondary' }}>{t('home.level', { n: i + 1 })}</Box>
                    <Box component="span" sx={{ fontFamily: MONO, fontSize: 14, fontWeight: 600 }}>{n}</Box>
                  </Box>))}
              </Box>
            </Tile>
            <Tile component={RouterLink} to={links.processes(projectId)} label={t('home.brs')} value={v.brs}
              note={t('home.agreedNote', { n: v.confirmed })} />
            {panel(frsOn, t('nav.frs'), links.frs(projectId), v.frs,
              t('home.reachNote', { n: v.with_fr, total: v.brs }))}
            {panel(true, t('nav.entities'), links.data(projectId), s.totals.entities, whole)}
            {panel(systemsOn, t('nav.interfaces'), links.interfaces(projectId), s.totals.interfaces, whole)}
            {panel(systemsOn, t('nav.systems'), links.applications(projectId), s.totals.systems, whole)}
            {panel(true, t('nav.organisation'), links.organisation(projectId), s.totals.org_units,
              `${t('home.orgNote', { n: s.totals.org_roles })}${whole ? ` · ${whole}` : ''}`)}
            <Tile label={t('home.attention')}>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5, pt: 0.5 }}>
                {frsOn && <Attention to={links.reports(projectId, 'coverage')} n={v.brs - v.with_fr} tone="caution" label={t('home.attention.brs')} />}
                {frsOn && <Attention to={links.frs(projectId, 'untraced')} n={s.totals.frs_without_br} tone="caution" label={t('home.attention.frs')} />}
                {s.totals.dfd_on && <Attention to={links.notReady(projectId)} n={v.not_ready_red + v.not_ready_amber} tone="caution"
                  label={t('home.attention.processes')} />}
                <Attention to={links.data(projectId)} n={toFinish} tone="caution" label={t('home.attention.entities')} />
                <Attention to={links.baselines(projectId)} n={s.totals.freeze_errors + s.totals.freeze_blocking} tone="escalate"
                  label={t('home.attention.freeze')} />
              </Box>
            </Tile>
          </Box>

          <Box sx={{ display: 'grid', gap: 2, alignItems: 'start', gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: 'minmax(0,1.7fr) minmax(300px,1fr)' } }}>
            <Card title={t('home.byArea')} action={<Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{t(isHidden('EFFORT') ? 'home.byAreaHint' : 'home.byAreaHintEffort')}</Typography>}
              bodySx={{ pt: 0 }}>
              {s.areas.length ? <AreaTable s={s} /> : <Typography sx={{ color: 'text.secondary' }}>{t('home.empty')}</Typography>}
            </Card>

            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
              <Card title={t('home.baselines')} action={<Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{t('home.baselinesHint')}</Typography>}
                bodySx={{ gap: 1 }}>
                {bl.isSuccess && !latest && <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>{t('baselines.none')}</Typography>}
                {(bl.data ?? []).slice(0, 5).map((b) => (
                  <ListRow key={b.baseline_id} component={RouterLink} to={links.baseline(projectId, b.baseline_id)}
                    sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
                    <Code sx={{ fontSize: 14, fontWeight: 600 }}>{b.version_label}</Code>
                    <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                      <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{fmtDate(b.frozen_at)}</Typography>
                      <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                        {b.client_approver_name ? t('home.approvedBy', { who: b.client_approver_name })
                          : b.awaiting_signoff ? t('home.awaiting') : ''}</Typography>
                    </Box>
                    <StatusChip code={b.status_code} label={b.status_label} />
                    {b.is_agreed && <AgreedChip />}
                  </ListRow>))}
              </Card>

              {latest && dq.data && (
                <Card title={t('home.changes', { label: latest.version_label })}
                  action={<Button size="small" variant="outlined" component={RouterLink}
                    to={links.baselines(projectId, latest.baseline_id, 'live')}>{t('home.openDiff')}</Button>}>
                  {CHANGES.every((c) => !dq.data.summary[c]) ? (
                    <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>{t('home.changesNone', { label: latest.version_label })}</Typography>
                  ) : (
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                      {CHANGES.filter((c) => dq.data.summary[c]).map((c) => (
                        <Tag key={c} tone={c === 'REMOVED' ? 'caution' : c === 'ADDED' ? 'ok' : 'purple'} size="lg">
                          {`${t(`home.change.${c}`)} · ${dq.data.summary[c]}`}</Tag>))}
                    </Box>)}
                </Card>)}
            </Box>
          </Box>
        </Box>
      )}
    </Page>
  );
}
