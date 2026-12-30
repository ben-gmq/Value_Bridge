import { useState } from 'react';
import { Link as RouterLink, useNavigate } from 'react-router-dom';
import { Alert, Box, Button, Checkbox, FormControlLabel, Link, Stack, TextField } from '@mui/material';
import { StorageBlockedError, useAuth } from '../../app/AuthContext';
import { links } from '../../app/links';
import { errorText } from '../../api/client';
import { BareShell } from '../../components/AppShell';
import { t } from '../../i18n/t';
import { AuthCard } from './AuthCard';

export default function LoginPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      await signIn(email, password, remember);
      navigate('/');
    } catch (err) {
      setError(err instanceof StorageBlockedError ? t('login.storageBlocked') : errorText(err, t('login.failed')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <BareShell>
      <AuthCard title={t('login.title')}>
        {error && <Alert severity="error">{error}</Alert>}
        <Box component="form" onSubmit={submit} noValidate>
          <Stack spacing={2}>
            <TextField id="login-email" label={t('login.email')} type="email" autoComplete="username"
              value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
            <TextField id="login-password" label={t('login.password')} type="password" autoComplete="current-password"
              value={password} onChange={(e) => setPassword(e.target.value)} required />
            <FormControlLabel control={<Checkbox id="login-remember" checked={remember} onChange={(e) => setRemember(e.target.checked)} />}
              label={t('login.remember')} />
            <Button type="submit" variant="contained" size="large" disabled={busy || !email || !password}>{t('login.submit')}</Button>
            <Link id="login-forgot" component={RouterLink} to={links.resetPassword()} state={{ email }}
              sx={{ alignSelf: 'center', fontSize: 14 }}>{t('login.forgot')}</Link>
          </Stack>
        </Box>
      </AuthCard>
    </BareShell>
  );
}
