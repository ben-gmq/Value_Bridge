import { createContext, useCallback, useContext, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/vb';
import { tokenStore } from '../api/client';

const AuthContext = createContext(null);

export class StorageBlockedError extends Error {}

export function AuthProvider({ children }) {
  const qc = useQueryClient();
  // The token lives in React state, not only in localStorage: a sign-in must re-render the
  // tree so the route guards see it (Gate 2 UAT — sign-in used to stay on /login).
  const [token, setToken] = useState(() => tokenStore.get());
  const me = useQuery({ queryKey: ['me', token], queryFn: api.me, enabled: Boolean(token), retry: false });

  const open = useCallback(async (accessToken) => {
    if (!tokenStore.set(accessToken)) throw new StorageBlockedError();
    qc.clear();
    await qc.fetchQuery({ queryKey: ['me', accessToken], queryFn: api.me });
    setToken(accessToken);
  }, [qc]);

  const signIn = useCallback(async (email, password, rememberMe) => {
    const res = await api.login({ email, password, remember_me: rememberMe });
    await open(res.access_token);
  }, [open]);

  const signOut = useCallback(() => {
    tokenStore.clear();
    qc.clear();
    setToken(null);
    window.location.assign('/login');
  }, [qc]);

  // G1: a password change ends every other session; this one carries on with the token the server hands back.
  const changePassword = useCallback(async (currentPassword, newPassword) => {
    const res = await api.changePassword({ current_password: currentPassword, new_password: newPassword });
    await open(res.access_token);
  }, [open]);

  // PW-6: the reset screen. Nothing is stored until the password is changed, so a refused change leaves no session.
  const resetPassword = useCallback(async (email, temporaryPassword, newPassword) => {
    const temp = await api.login({ email, password: temporaryPassword, remember_me: false });
    const res = await api.changePassword({ current_password: temporaryPassword, new_password: newPassword }, temp.access_token);
    await open(res.access_token);
  }, [open]);

  const value = useMemo(() => ({
    me: me.data, loading: Boolean(token) && me.isLoading, signedIn: Boolean(token) && Boolean(me.data),
    isAdmin: Boolean(me.data?.user?.is_platform_admin),
    mustChangePassword: Boolean(me.data?.must_change_password), signIn, signOut, changePassword, resetPassword,
  }), [me.data, me.isLoading, token, signIn, signOut, changePassword, resetPassword]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
