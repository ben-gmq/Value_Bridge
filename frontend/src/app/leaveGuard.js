import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useBackGuard } from './backGuard';

export function useLeaveGuard(read) {
  const location = useLocation();
  const navigate = useNavigate();
  const [leave, setLeave] = useState(null);
  const latest = useRef(read);
  useEffect(() => { latest.current = read; });

  useEffect(() => {
    const onClick = (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target.closest?.('a[href]');
      if (!a || a.target === '_blank' || a.hasAttribute('download')) return;
      const url = new URL(a.href, window.location.href);
      if (url.origin !== window.location.origin) return;
      if (url.pathname === location.pathname && url.search === location.search) return;
      const state = latest.current();
      if (!state) return;
      e.preventDefault(); e.stopPropagation();
      setLeave({ state, go: () => navigate(url.pathname + url.search + url.hash) });
    };
    document.addEventListener('click', onClick, true);
    return () => document.removeEventListener('click', onClick, true);
  }, [location.pathname, location.search, navigate]);

  useBackGuard((target) => {
    const state = latest.current();
    if (!state) return false;
    setLeave({ state, go: () => navigate(target) });
    return true;
  });

  return [leave, setLeave];
}
