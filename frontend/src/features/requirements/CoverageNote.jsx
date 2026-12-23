import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField } from '@mui/material';
import { errorText, isStale } from '../../api/client';
import { t } from '../../i18n/t';

const NOTE_MAX = 4000;
const ERR_SX = { whiteSpace: 'pre-wrap' };

/** The note on a requirement ↔ function requirement link: how much of the requirement the FR covers. */
export function NoteField({ value, onChange, autoFocus }) {
  return (
    <TextField id="brfr-note" label={t('requirements.frs.note')} helperText={t('requirements.frs.noteHint')}
      multiline minRows={2} fullWidth autoFocus={autoFocus} value={value} onChange={(e) => onChange(e.target.value)}
      slotProps={{ htmlInput: { maxLength: NOTE_MAX } }} />
  );
}

export function EditNoteDialog({ row, save, onClose, onDone, onStale }) {
  const [note, setNote] = useState(row.coverage_note ?? '');
  const [error, setError] = useState('');
  const m = useMutation({
    mutationFn: () => save(row, note.trim() || null),
    onSuccess: () => { onDone(); onClose(); },
    // sara M-1: a stale note closes the dialog and refreshes, so a retry starts from the fresh row.
    onError: (err) => { if (isStale(err)) { onStale(); onClose(); } else setError(errorText(err, t('common.saveFailed'))); },
  });
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('requirements.frs.note')}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={ERR_SX}>{error}</Alert>}
        <Box sx={{ mt: 1 }}><NoteField value={note} onChange={setNote} autoFocus /></Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('common.cancel')}</Button>
        <Button variant="contained" disabled={m.isPending} onClick={() => { setError(''); m.mutate(); }}>{t('common.save')}</Button>
      </DialogActions>
    </Dialog>
  );
}
