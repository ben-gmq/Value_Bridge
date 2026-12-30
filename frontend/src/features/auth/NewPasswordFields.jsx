import { TextField } from '@mui/material';
import { t } from '../../i18n/t';

const MIN = 10;

export const newPasswordOk = (next, repeat) => next.length >= MIN && repeat === next;

// The new password and its repeat, with the one rule shown — the change and the reset screens share it.
export function NewPasswordFields({ next, setNext, repeat, setRepeat }) {
  const mismatch = repeat.length > 0 && repeat !== next;
  return (
    <>
      <TextField id="password-new" type="password" autoComplete="new-password" required label={t('password.new')}
        value={next} onChange={(e) => setNext(e.target.value)}
        error={next.length > 0 && next.length < MIN} helperText={t('password.rule', { n: MIN })} />
      <TextField id="password-repeat" type="password" autoComplete="new-password" required label={t('password.repeat')}
        value={repeat} onChange={(e) => setRepeat(e.target.value)}
        error={mismatch} helperText={mismatch ? t('password.mismatch') : ' '} />
    </>
  );
}
