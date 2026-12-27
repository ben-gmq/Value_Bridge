import { useCodes } from '../../app/useCodes';
import { Tag } from '../../components/kit';

export const OFFER_RETIRE_BR = false;

const STATUS_TONE = { DRAFT: 'neutral', CONFIRMED: 'ok', BASELINED: 'purple', SUPERSEDED: 'neutral' };

export function BrStatusTag({ code, behaviour, label, sx }) {
  return <Tag tone={STATUS_TONE[code] ?? (behaviour === 'AGREED' ? 'ok' : 'neutral')} sx={sx}>{label}</Tag>;
}

export const NOT_USED = 'NOT_USED';
export const NOT_JUDGED = 'NOT_JUDGED';
const FIT_TONE = { FIT: 'ok', GAP: 'caution', NOT_USED: 'neutral', NOT_JUDGED: 'navy' };

export function FitTag({ projectId, behaviour, code }) {
  const { codes, getLabel } = useCodes(projectId, 'BR_SYSTEM_FIT');
  const shown = code ?? codes.find((c) => c.behaviour_code === behaviour)?.code;
  return <Tag tone={FIT_TONE[behaviour] ?? 'neutral'}>{shown ? getLabel(shown) : ''}</Tag>;
}

export const systemLabel = (a) => `${a.application_code} ${a.application_name}`;

export const pillBox = (th) => ({
  display: 'inline-flex', alignItems: 'center', borderRadius: 999, bgcolor: th.vars.palette.background.field,
  border: `1px solid ${th.vars.palette.divider}`,
});
