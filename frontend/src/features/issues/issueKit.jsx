import { Status, Tag } from '../../components/kit';

export function IssueStatus({ issue, label, size }) {
  return <Status tone={issue.status_behaviour === 'CLOSED' ? 'ok' : 'neutral'} size={size}>{label}</Status>;
}

export function SeverityTag({ code, label }) {
  return <Tag tone={code === 'CRITICAL' ? 'escalate' : 'neutral'}>{label}</Tag>;
}
