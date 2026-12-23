import { Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material';
import { t } from '../i18n/t';

// Leaving with unsaved text asks first (DR 10d-1): what is unsaved, then Save / Discard / Keep editing.
export function LeaveDialog({ pending, onStay, onDiscard, onSave, saving }) {
  if (!pending) return null;
  const { count, draft, name } = pending.state;
  return (
    <Dialog open onClose={onStay} maxWidth="xs" fullWidth>
      <DialogTitle>{t('processes.leave.title')}</DialogTitle>
      <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
        {count > 0 && <Typography>{t('processes.leave.body', { name, n: count })}</Typography>}
        {draft && <Typography>{t('processes.leave.draft')}</Typography>}
      </DialogContent>
      <DialogActions>
        <Button onClick={onStay}>{t('processes.leave.stay')}</Button>
        <Button color="warning" onClick={onDiscard}>{t('processes.leave.discard')}</Button>
        {count > 0 && <Button variant="contained" disabled={saving} onClick={onSave}>{t('processes.leave.save')}</Button>}
      </DialogActions>
    </Dialog>
  );
}
