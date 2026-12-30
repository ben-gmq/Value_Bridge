import { useState } from 'react';
import { Link as RouterLink, useLocation, useNavigate } from 'react-router-dom';
import { Alert, Box, Button, Stack, TextField } from '@mui/material';
import { StorageBlockedError, useAuth } from '../../app/AuthContext';
import { errorText } from '../../api/client';
import { BareShell } from '../../components/AppShell';
import { t } from '../../i18n/t';
import { AuthCard } from './AuthCard';
import { NewPasswordFields, newPasswordOk } from './NewPasswordFields';

// PW-6: opened from the login screen. The temporary password still comes from an administrator (A-14, no e-mail).
export default function ResetPasswordPage() {
  const { resetPassword } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState(useLocation().state?.email ?? '');
  const [temporary, setTemporary] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const ready = email && temporary && newPasswordOk(next, repeat) && !busy;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    setError('');
    setBusy(true);
    try {
      await resetPassword(email, temporary, next);
      navigate('/');
    } catch (err) {
      setError(err instanceof StorageBlockedError ? t('login.storageBlocked') : errorText(err, t('password.failed')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <BareShell>
      <AuthCard title={t('reset.title')} intro={t('reset.intro')}>
        {error && <Alert severity="error">{error}</Alert>}
        <Box component="form" onSubmit={submit} noValidate>
          <Stack spacing={2}>
            <TextField id="reset-email" label={t('login.email')} type="email" autoComplete="username"
              value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
            <TextField id="reset-temporary" label={t('password.temporary')} type="password" autoComplete="off"
              value={temporary} onChange={(e) => setTemporary(e.target.value)} required />
            <NewPasswordFields next={next} setNext={setNext} repeat={repeat} setRepeat={setRepeat} />
            <Button type="submit" variant="contained" size="large" disabled={!ready}>{t('reset.submit')}</Button>
            <Button component={RouterLink} to="/login">{t('reset.back')}</Button>
          </Stack>
        </Box>
      </AuthCard>
    </BareShell>
  );
}
