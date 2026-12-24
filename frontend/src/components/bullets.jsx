import { useRef } from 'react';
import { Button } from '@mui/material';
import FormatListBulletedRounded from '@mui/icons-material/FormatListBulletedRounded';
import { t } from '../i18n/t';

// Bullet points in a plain text box (HR-3). A bullet is ordinary text ("• " at the start of a line), so the stored
// value stays plain text: nothing to convert, and every report, export and import shows it as typed.
const MARK = '• ';
const BULLET = /^(\s*)([•*-])[ \t]+/;

/** Replace [from, to) as if typed: the browser's own undo keeps working and React hears the change. */
function replaceText(el, from, to, text) {
  el.focus();
  el.setSelectionRange(from, to);
  const done = text ? document.execCommand('insertText', false, text) : document.execCommand('delete');
  if (done) return;
  el.setRangeText(text, from, to, 'end');
  el.dispatchEvent(new Event('input', { bubbles: true }));
}

const lineStart = (value, at) => value.lastIndexOf('\n', at - 1) + 1;
const lineEnd = (value, at) => { const i = value.indexOf('\n', at); return i < 0 ? value.length : i; };

/** Enter on a bullet starts the next one; Enter on an empty bullet ends the list. Never while an input method composes. */
function onEnter(e) {
  if (e.key !== 'Enter' || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey || e.nativeEvent.isComposing || e.target.readOnly) return;
  const el = e.target;
  const from = lineStart(el.value, el.selectionStart);
  const before = el.value.slice(from, el.selectionStart);
  const m = before.match(BULLET);
  if (!m) return;
  e.preventDefault();
  const emptyBullet = el.selectionStart === el.selectionEnd && el.value.slice(from, lineEnd(el.value, el.selectionEnd)).trim() === m[2];
  if (emptyBullet) replaceText(el, from, lineEnd(el.value, el.selectionEnd), '');
  else replaceText(el, el.selectionStart, el.selectionEnd, `\n${m[1]}${m[2]} `);
}

/** The lines the selection touches become bullets, or stop being bullets when they all are. */
function toggle(el) {
  const from = lineStart(el.value, el.selectionStart);
  const to = lineEnd(el.value, el.selectionEnd);
  const lines = el.value.slice(from, to).split('\n');
  const filled = lines.filter((l) => l.trim() !== '');
  const off = filled.length > 0 && filled.every((l) => BULLET.test(`${l} `));
  const next = lines.map((l) => {
    if (off) return `${l} `.replace(BULLET, '$1').trimEnd();
    if ((l.trim() === '' && lines.length > 1) || BULLET.test(`${l} `)) return l;
    return l.replace(/^(\s*)/, `$1${MARK}`);
  });
  replaceText(el, from, to, next.join('\n'));
}

/** `ref` goes to the text box's `inputRef`, `onKeyDown` to its key handler; `button` is the visible way in. */
export function useBullets(disabled) {
  const ref = useRef(null);
  const button = disabled ? null : (
    <Button size="small" startIcon={<FormatListBulletedRounded />} sx={{ minHeight: 0, py: 0, px: 1 }}
      onMouseDown={(e) => e.preventDefault()} onClick={() => ref.current && toggle(ref.current)}>{t('common.bullets')}</Button>);
  return { ref, onKeyDown: onEnter, button };
}
