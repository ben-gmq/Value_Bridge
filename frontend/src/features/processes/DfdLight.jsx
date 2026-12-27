import { useQuery } from '@tanstack/react-query';
import { Box, Tooltip } from '@mui/material';
import CheckCircleRounded from '@mui/icons-material/CheckCircleRounded';
import WarningAmberRounded from '@mui/icons-material/WarningAmberRounded';
import CancelRounded from '@mui/icons-material/CancelRounded';
import CheckRounded from '@mui/icons-material/CheckRounded';
import { dfdRuleApi } from '../../api/scope';
import { keys } from '../../app/links';
import { Tag } from '../../components/kit';
import { t } from '../../i18n/t';

const LOOK = {
  READY: { tone: 'ok', Icon: CheckCircleRounded },
  PARTIAL: { tone: 'caution', Icon: WarningAmberRounded },
  NOT_READY: { tone: 'escalate', Icon: CancelRounded },
};

export function useDfdRule(projectId) {
  const q = useQuery({ queryKey: keys.dfdRule(projectId), queryFn: () => dfdRuleApi.get(projectId),
    enabled: Boolean(projectId) });
  return { ruleFor: (bfcSet) => q.data?.charts.find((c) => c.bfc_set_code === bfcSet)?.codes ?? null, data: q.data,
    error: q.error, isLoading: q.isLoading };
}

const bullets = (codes) => codes.map((code) => `• ${t(`processes.dfdLight.element.${code}`)}`);

export function lightTip(light, missing = [], advised = []) {
  if (light === 'READY') return t('processes.dfdLight.tipReady');
  if (light === 'NOT_READY') {
    return [t('processes.dfdLight.stillNeeded'), ...bullets(missing), t('processes.dfdLight.blocks'),
      ...(advised.length ? [t('processes.dfdLight.alsoRecommended'), ...bullets(advised)] : [])].join('\n');
  }
  return [t('processes.dfdLight.recommendedMissing'), ...bullets(advised), t('processes.dfdLight.passes')].join('\n');
}

export function DfdLight({ light, missing, advised, size = 'md', sx }) {
  const look = LOOK[light];
  if (!look) return null;
  const label = `${t('processes.dfdLight.label')}: ${t(`processes.dfdLight.${light}`)}. ${lightTip(light, missing, advised)}`;
  const tip = <Box component="span" sx={{ whiteSpace: 'pre-line' }}>{`${t(`processes.dfdLight.${light}`)}\n${lightTip(light, missing, advised)}`}</Box>;
  if (size === 'icon') {
    return (
      <Tooltip title={tip}>
        <Box component="span" role="img" aria-label={label} sx={(th) => ({ display: 'inline-grid', placeItems: 'center', flex: 'none',
          width: 22, height: 22, borderRadius: '50%', bgcolor: th.vars.palette.status[`${look.tone}Bg`],
          color: th.vars.palette.status[look.tone], ...sx })}>
          <look.Icon aria-hidden sx={{ fontSize: 15 }} />
        </Box>
      </Tooltip>
    );
  }
  return (
    <Tooltip title={<Box component="span" sx={{ whiteSpace: 'pre-line' }}>{lightTip(light, missing, advised)}</Box>}>
      <Box component="span" tabIndex={0} aria-label={label}
        sx={{ display: 'inline-flex', flex: 'none', borderRadius: 999, '&:focus-visible': { outline: '2px solid', outlineOffset: 1 }, ...sx }}>
        <Tag tone={look.tone} size="lg" icon={<look.Icon aria-hidden sx={{ fontSize: 16 }} />}>
          {t(`processes.dfdLight.${light}`)}</Tag>
      </Box>
    </Tooltip>
  );
}

export function LightCounts({ counts }) {
  return (
    <Box component="span" sx={{ display: 'inline-flex', flexWrap: 'wrap', columnGap: 1, rowGap: 0.25, fontSize: 12 }}>
      {Object.entries(LOOK).map(([light, { tone, Icon }]) => (
        <Box component="span" key={light} sx={(th) => ({ display: 'inline-flex', alignItems: 'center', gap: 0.4,
          color: counts[light] ? th.vars.palette.status[tone] : th.vars.palette.brand.muted })}>
          <Icon aria-hidden sx={{ fontSize: 13 }} />{t(`processes.dfdLight.count.${light}`, { n: counts[light] })}
        </Box>
      ))}
    </Box>
  );
}

export function DfdMark({ dfd, element, named = false }) {
  if (!dfd || !(dfd.rule ?? []).includes(element)) return null;
  const met = !dfd.missing.includes(element);
  const tip = `${t('processes.dfdMark.note')} — ${t(`processes.dfdMark.element.${element}`)}. ${t(met ? 'processes.dfdMark.met' : 'processes.dfdMark.missing')}`;
  return (
    <Tooltip title={tip}>
      <Box component="span" role="img" aria-label={tip} sx={(th) => ({ display: 'inline-flex', alignItems: 'center', gap: 0.4, flex: 'none',
        height: 20, px: 0.75, borderRadius: 999, border: `1px solid ${th.vars.palette.divider}`, fontSize: 12.5, fontWeight: 700,
        letterSpacing: 0.3, color: th.vars.palette.brand.muted, verticalAlign: 'middle' })}>
        {t(named ? `processes.dfdMark.name.${element}` : 'processes.dfdMark.label')}
        {met ? <CheckRounded aria-hidden sx={(th) => ({ fontSize: 14, color: th.vars.palette.status.ok })} />
          : <Box component="span" aria-hidden sx={(th) => ({ width: 6, height: 6, borderRadius: '50%', bgcolor: th.vars.palette.status.caution })} />}
      </Box>
    </Tooltip>
  );
}
