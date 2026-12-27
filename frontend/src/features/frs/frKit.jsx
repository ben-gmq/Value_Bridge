import { Alert, Box, Stack } from '@mui/material';
import { Code, Status } from '../../components/kit';
import { t, tOr } from '../../i18n/t';

export const INTERFACE = 'INTERFACE';

export const systemOptions = (apps, current) => {
  const out = (apps ?? []).filter((a) => a.is_active && a.lifecycle_code !== 'AS_IS')
    .map((a) => ({ value: a.application_id, label: `${a.application_code} ${a.application_name}` }));
  if (current && !out.some((o) => o.value === current.application_id)) {
    out.unshift({ value: current.application_id,
      label: current.application_code ? `${current.application_code} ${current.application_name}` : t('frs.loading') });
  }
  return out;
};

export const warningList = (ws) => (Array.isArray(ws) ? ws : [])
  .map((w) => (typeof w === 'string' ? { code: w, frs: [] } : { code: w?.code, frs: w?.frs ?? [] }))
  .filter((w) => w.code);

export function FrWarnings({ warnings, onClose }) {
  const list = warningList(warnings);
  if (!list.length) return null;
  return (
    <Stack spacing={1} sx={{ mb: 2 }}>
      {list.map((w) => (
        <Alert key={w.code} severity="warning" onClose={onClose}>
          {tOr(`frs.warn.${w.code}`, { frs: w.frs.join(', ') }, w.code)}</Alert>
      ))}
    </Stack>
  );
}

export function CodeTitle({ code, name, tone = 'navy' }) {
  return <><Code tone={tone} sx={{ fontSize: 22, mr: 1.5, fontWeight: 500 }}>{code}</Code>{name}</>;
}

export function SaveState({ version, dirty, retired }) {
  if (retired) return <Status tone="neutral" size="sm">{t('frs.kit.retired')}</Status>;
  if (dirty) return <Status tone="caution" size="sm">{t('frs.kit.unsaved')}</Status>;
  return <Status tone="ok" size="sm">{t('frs.kit.saved', { v: version })}</Status>;
}

export function TwoCol({ main, side, sideWidth = 360 }) {
  return (
    <Box sx={{ display: 'grid', gap: 2, alignItems: 'start',
      gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: `minmax(0,1fr) ${sideWidth}px` } }}>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>{main}</Box>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>{side}</Box>
    </Box>
  );
}

export function TileRow({ children, min = 200 }) {
  return (
    <Box sx={{ display: 'grid', gap: 2, mb: 2, gridTemplateColumns: `repeat(auto-fit, minmax(min(100%, ${min}px), 1fr))` }}>
      {children}
    </Box>
  );
}

export function Toolbar({ children }) {
  return (
    <Stack direction="row" useFlexGap sx={{ alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>{children}</Stack>
  );
}

export const GRID_SX = (th) => ({
  border: 0, bgcolor: 'transparent', '--DataGrid-containerBackground': th.vars.palette.background.subtle,
  '& .MuiDataGrid-columnHeaders': { borderRadius: '14px' },
  '& .MuiDataGrid-columnHeaderTitle': { fontWeight: 600, fontSize: 12.5, color: th.vars.palette.brand.muted },
  '& .MuiDataGrid-row': { cursor: 'pointer' },
});

export function TableFrame({ children }) {
  return (
    <Box sx={(th) => ({ border: `1px solid ${th.vars.palette.divider}`, borderRadius: '16px', overflowX: 'auto', minWidth: 0,
      '& thead tr': { bgcolor: th.vars.palette.background.subtle } })}>
      {children}
    </Box>
  );
}
