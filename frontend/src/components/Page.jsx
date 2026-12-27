import { Alert, Box, Stack, Typography } from '@mui/material';
import { usePageCrumb } from './AppShell';

export function Page({ title, subtitle, eyebrow, crumb, actions, error, children }) {
  usePageCrumb(crumb);
  return (
    <Box>
      <Stack direction="row" useFlexGap sx={{ alignItems: 'flex-end', justifyContent: 'space-between', mb: 2.5, gap: 2, flexWrap: 'wrap' }}>
        <Box sx={{ flex: '1 1 320px', minWidth: 0 }}>
          {eyebrow && <Box sx={{ mb: 0.5 }}>{eyebrow}</Box>}
          <Typography variant="h5" component="h1" sx={{ color: 'brand.title', wordBreak: 'break-word' }}>{title}</Typography>
          {subtitle && <Typography sx={{ fontSize: 13.5, color: 'text.secondary', mt: 0.5 }}>{subtitle}</Typography>}
        </Box>
        {actions && <Stack direction="row" useFlexGap sx={{ gap: 1.25, flexWrap: 'wrap', alignItems: 'center' }}>{actions}</Stack>}
      </Stack>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {children}
    </Box>
  );
}

export function WrapperBox({ children }) {
  return (
    <Box sx={{ mb: 3, mt: 2, p: 2, bgcolor: 'background.subtle', borderRadius: '14px', border: 1, borderColor: 'divider' }}>
      <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: 'wrap', alignItems: 'center' }}>
        {children}
      </Stack>
    </Box>
  );
}
