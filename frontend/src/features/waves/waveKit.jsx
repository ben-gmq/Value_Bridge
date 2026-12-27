import { Status } from '../../components/kit';

const TONE = { IN_DELIVERY: 'ok', CANCELLED: 'caution' };

export function WaveStatus({ code, label, size = 'sm' }) {
  return <Status tone={TONE[code] ?? 'neutral'} size={size}>{label}</Status>;
}

export const fmtDays = (v) => Number(v ?? 0).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const fmtPct = (v) => String(Number(v));
