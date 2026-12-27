import AddCircleOutlineIcon from '@mui/icons-material/AddCircleOutlined';
import EditOutlinedIcon from '@mui/icons-material/EditOutlined';
import RemoveCircleOutlineIcon from '@mui/icons-material/RemoveCircleOutlined';
import SwapVertIcon from '@mui/icons-material/SwapVert';
import VerifiedOutlinedIcon from '@mui/icons-material/VerifiedOutlined';
import { Tag } from '../../components/kit';
import { t, tOr } from '../../i18n/t';

const CHANGE = {
  ADDED: { icon: AddCircleOutlineIcon, tone: 'purple' },
  CHANGED: { icon: EditOutlinedIcon, tone: 'navy' },
  REMOVED: { icon: RemoveCircleOutlineIcon, tone: 'teal' },
  MOVED: { icon: SwapVertIcon, tone: 'neutral' },
};
export const CHANGE_KINDS = Object.keys(CHANGE);

export function ChangeTag({ kind }) {
  const c = CHANGE[kind];
  const Icon = c.icon;
  return <Tag tone={c.tone} icon={<Icon sx={{ fontSize: 14 }} aria-hidden />}>{t(`baselines.change.${kind}`)}</Tag>;
}

export function StatusChip({ code, label }) {
  const tone = code === 'APPROVED' ? 'ok' : code === 'FROZEN' ? 'navy' : 'neutral';
  return <Tag tone={tone}>{label ?? code}</Tag>;
}

export function AgreedChip() {
  return (
    <Tag tone="ok" icon={<VerifiedOutlinedIcon sx={{ fontSize: 14 }} aria-hidden />}>
      <span title={t('baselines.agreedHelp')}>{t('baselines.agreed')}</span>
    </Tag>
  );
}

export function splitLabel(label = '') {
  const m = /^([A-Z]{2,4}-\d+|\d{2}(?:\.\d{2})*)\s+(?:·\s+)?(?![↔·])(.+)$/s.exec(label);
  return m ? { code: m[1], name: m[2] } : { code: '', name: label };
}

const DATE = { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Bangkok' };
export const fmtDate = (v) => (v ? new Date(v.length === 10 ? `${v}T00:00:00+07:00` : v).toLocaleDateString('en-GB', DATE) : '');
export const fmtDateTime = (v) => (v ? new Date(v).toLocaleString('en-GB', { ...DATE, hour: '2-digit', minute: '2-digit' }) : '');

const words = (c) => c.replace(/_/g, ' ').replace(/^./, (x) => x.toUpperCase());
export const fieldLabel = (c) => tOr(`baselines.field.${c}`, {}, words(c));
export const entityLabel = (e) => tOr(`baselines.entity.${e}`, {}, words(e));
export const areaLabel = (a) => t(`baselines.area.${a}`);

export function fmtValue(v) {
  if (v === null || v === undefined || v === '') return '—';
  if (typeof v === 'boolean') return v ? t('baselines.yes') : t('baselines.no');
  return String(v);
}

export const fmtDays = (n) => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : '0');

export const lineLabel = (k) => tOr(`baselines.line.${k}`, {}, words(k));
