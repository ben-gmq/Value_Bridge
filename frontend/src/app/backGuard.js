import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router-dom';

const guards = [];
let here = null;

const urlOf = (l) => l.pathname + l.search + l.hash;

window.addEventListener('popstate', (e) => {
  if (!here) return;
  const target = urlOf(window.location);
  for (let i = guards.length - 1; i >= 0; i -= 1) {
    if (guards[i](target)) {
      e.stopImmediatePropagation();
      window.history.pushState(here.state, '', here.url);
      return;
    }
  }
}, true);

export function useBackGuard(onBack) {
  const location = useLocation();
  const latest = useRef(onBack);
  useEffect(() => { latest.current = onBack; });
  useEffect(() => {
    here = { url: urlOf(location), state: window.history.state };
  }, [location]);
  useEffect(() => {
    const guard = (target) => latest.current(target);
    guards.push(guard);
    return () => { guards.splice(guards.indexOf(guard), 1); };
  }, []);
}
