// Small presentation helpers for the requirement screens (D-51, mockup 03). No logic lives here.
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

// The pill box shared by the RACI toggle and the solution tags: field fill, hairline, fully round.
export const pillBox = (th) => ({
  display: 'inline-flex', alignItems: 'center', borderRadius: 999, bgcolor: th.vars.palette.background.field,
  border: `1px solid ${th.vars.palette.divider}`,
});
