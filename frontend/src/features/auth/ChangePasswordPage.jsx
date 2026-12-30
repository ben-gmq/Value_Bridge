import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Alert, Box, Button, Stack, TextField } from '@mui/material';
import { StorageBlockedError, useAuth } from '../../app/AuthContext';
import { errorText } from '../../api/client';
import { BareShell } from '../../components/AppShell';
import { t } from '../../i18n/t';
import { AuthCard } from './AuthCard';
import { NewPasswordFields, newPasswordOk } from './NewPasswordFields';

// G1: every user changes their own password here. `forced` — signed in with a temporary password an admin set: the
// page stands alone (no rail, nothing else reachable; the server refuses everything else too) until it is changed.
export default function ChangePasswordPage({ forced = false }) {
  const { changePassword, signOut } = useAuth();
  const navigate = useNavigate();
  const [done, setDone] = useState(false);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const ready = current && newPasswordOk(next, repeat) && !busy;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    setError('');
    setBusy(true);
    try {
      await changePassword(current, next);
      setCurrent(''); setNext(''); setRepeat('');
      if (forced) navigate('/');          // the forced page gives way to the app as soon as /auth/me says so
      else setDone(true);
    } catch (err) {
      setError(err instanceof StorageBlockedError ? t('login.storageBlocked') : errorText(err, t('password.failed')));
    } finally {
      setBusy(false);
    }
  };

  const card = (
    <AuthCard title={t(forced ? 'password.forcedTitle' : 'password.title')}
      intro={t(forced ? 'password.forcedIntro' : 'password.intro')}>
      {error && <Alert severity="error">{error}</Alert>}
      {done ? (
        <Stack spacing={2}>
          <Alert severity="success">{t('password.changed')}</Alert>
          <Button variant="contained" onClick={() => navigate('/')}>{t('password.continue')}</Button>
        </Stack>
      ) : <Box component="form" onSubmit={submit} noValidate>
        <Stack spacing={2}>
          <TextField id="password-current" type="password" autoComplete="current-password" autoFocus required
            label={t(forced ? 'password.temporary' : 'password.current')}
            value={current} onChange={(e) => setCurrent(e.target.value)} />
          <NewPasswordFields next={next} setNext={setNext} repeat={repeat} setRepeat={setRepeat} />
          <Button type="submit" variant="contained" size="large" disabled={!ready}>{t('password.submit')}</Button>
          {forced
            ? <Button onClick={signOut}>{t('signout')}</Button>
            : <Button onClick={() => navigate(-1)}>{t('password.cancel')}</Button>}
        </Stack>
      </Box>}
    </AuthCard>
  );
  return forced ? <BareShell>{card}</BareShell>
    : <Box sx={{ display: 'flex', justifyContent: 'center', pt: { xs: 2, sm: 6 } }}>{card}</Box>;
}
