import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useBackGuard } from './backGuard';

/**
 * Asks before a screen with unsaved text is left (DR 10d-1). `read()` returns what is unsaved ({ count, name, draft })
 * or null. Returns [leave, setLeave]: { state, go } while the question is open, shown by components/LeaveDialog.
 */
export function useLeaveGuard(read) {
  const location = useLocation();
  const navigate = useNavigate();
  const [leave, setLeave] = useState(null);
  const latest = useRef(read);
  useEffect(() => { latest.current = read; });

  // A link elsewhere (the rail, a breadcrumb, a chip in the panel) is asked about too. The app uses a plain
  // BrowserRouter, so there is no route blocker: in-app links are caught at the document, before React Router.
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

  // Back / Forward too (sara L5, VB-010): app/backGuard stops the move before React Router sees it; on Save or
  // Discard the dialog goes where the button was taking the user.
  useBackGuard((target) => {
    const state = latest.current();
    if (!state) return false;
    setLeave({ state, go: () => navigate(target) });
    return true;
  });

  return [leave, setLeave];
}
