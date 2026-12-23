// Small presentation helpers for the requirement screens (D-51, mockup 03). No logic lives here.
import { useCodes } from '../../app/useCodes';
import { Tag } from '../../components/kit';

// DR 10d-5 (pending Ben, recommended yes): a requirement retires only with its process step — retiring the
// step retires both, and after D-64 a to-be process without a live BR has nowhere to record its roles. Every
// BR belongs to a to-be process (as-is steps carry none), so this one flag hides "Retire requirement" on the
// process panel's menu and on the requirement page. Flip to true to offer it again.
export const OFFER_RETIRE_BR = false;

// BR status → tag tone; a status a project added takes the tone of its behaviour (SB-5). Presentation only: what a
// person may set is SYSTEM_SET_STATUSES in BrEditor and in business_requirement on the server.
const STATUS_TONE = { DRAFT: 'neutral', CONFIRMED: 'ok', BASELINED: 'purple', SUPERSEDED: 'neutral' };

export function BrStatusTag({ code, behaviour, label, sx }) {
  return <Tag tone={STATUS_TONE[code] ?? (behaviour === 'AGREED' ? 'ok' : 'neutral')} sx={sx}>{label}</Tag>;
}

// UF-4: the verdict on a system a requirement names, by behaviour (law 5); the label is the list's.
export const NOT_USED = 'NOT_USED';
export const NOT_JUDGED = 'NOT_JUDGED';
const FIT_TONE = { FIT: 'ok', GAP: 'caution', NOT_USED: 'neutral', NOT_JUDGED: 'navy' };

export function FitTag({ projectId, behaviour, code }) {
  const { codes, getLabel } = useCodes(projectId, 'BR_SYSTEM_FIT');
  const shown = code ?? codes.find((c) => c.behaviour_code === behaviour)?.code;
  return <Tag tone={FIT_TONE[behaviour] ?? 'neutral'}>{shown ? getLabel(shown) : ''}</Tag>;
}

export const systemLabel = (a) => `${a.application_code} ${a.application_name}`;

// The pill box of the RACI toggle: field fill, hairline, fully round.
export const pillBox = (th) => ({
  display: 'inline-flex', alignItems: 'center', borderRadius: 999, bgcolor: th.vars.palette.background.field,
  border: `1px solid ${th.vars.palette.divider}`,
});
