import { useCallback, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Accordion, AccordionDetails, AccordionSummary, Box, Typography } from '@mui/material';
import ExpandMoreRounded from '@mui/icons-material/ExpandMoreRounded';
import { bfcApi, brApi, frApi, partyApi } from '../../api/scope';
import { keys } from '../../app/links';
import { useAuth } from '../../app/AuthContext';
import { t } from '../../i18n/t';

const storeKey = (userId) => `vb.processPanel.open.${userId ?? 'anon'}`;

const OPEN_FIRST = ['brsystems', 'frs'];
const KNOWN = ['frs', 'parties', 'description', 'systems'];

function readChoices(userId) {
  try {
    const raw = window.localStorage.getItem(storeKey(userId));
    if (raw == null) return {};
    const v = JSON.parse(raw);
    if (Array.isArray(v)) {
      const open = v.includes('delivery') ? [...v.filter((k) => k !== 'delivery'), ...OPEN_FIRST] : v;
      return Object.fromEntries(KNOWN.map((k) => [k, open.includes(k)]));
    }
    return v && typeof v === 'object' ? v : {};
  } catch {
    return {};
  }
}

export function useOpenSections() {
  const { me } = useAuth() ?? {};
  const userId = me?.user?.app_user_id ?? me?.user?.email;
  const [choices, setChoices] = useState(() => readChoices(userId));
  const isOpen = useCallback((key, filled) => (key in choices ? Boolean(choices[key])
    : OPEN_FIRST.includes(key) && Boolean(filled)), [choices]);
  const toggle = useCallback((key, wasOpen) => setChoices((prev) => {
    const next = { ...prev, [key]: !wasOpen };
    try { window.localStorage.setItem(storeKey(userId), JSON.stringify(next)); } catch { /* storage blocked: keep it in memory */ }
    return next;
  }), [userId]);
  return { isOpen, toggle };
}

export function PanelSection({ id, title, count, summary, sections, children }) {
  const expanded = sections.isOpen(id, count > 0);
  return (
    <Accordion disableGutters elevation={0} expanded={expanded} onChange={() => sections.toggle(id, expanded)}
      sx={(th) => ({ bgcolor: 'transparent', borderTop: `1px solid ${th.vars.palette.divider}`, borderRadius: 0,
        '&::before': { display: 'none' } })}>
      <AccordionSummary expandIcon={<ExpandMoreRounded />} aria-controls={`sec-${id}-body`} id={`sec-${id}-head`}
        sx={{ px: 0, minHeight: 52, '& .MuiAccordionSummary-content': { my: 1, minWidth: 0, alignItems: 'baseline', gap: 1 } }}>
        <Typography component="h3" sx={{ fontSize: 14, fontWeight: 600, flex: 'none' }}>{title}</Typography>
        {count != null && (
          <Box component="span" sx={(th) => ({ fontSize: 12.5, fontWeight: 600, color: th.vars.palette.brand.muted, flex: 'none' })}>
            {count}</Box>)}
        {summary && !expanded && (
          <Box component="span" sx={(th) => ({ fontSize: 12.5, color: th.vars.palette.brand.muted, minWidth: 0,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' })}>{summary}</Box>)}
      </AccordionSummary>
      <AccordionDetails id={`sec-${id}-body`} sx={{ px: 0, pt: 0, pb: 2, display: 'flex', flexDirection: 'column', gap: 2.5 }}>
        {children}
      </AccordionDetails>
    </Accordion>
  );
}

const firstLine = (s) => (s ?? '').split('\n').find((l) => l.trim())?.trim() ?? '';
const listSummary = (names) => (names.length ? names.join(' · ') : t('processes.sec.none'));

export function useSectionFacts({ projectId, br, nodeId, brSystemsOn, frsOn, partiesOn, systemsOn }) {
  const brId = br?.br_id;
  const brSystemsQ = useQuery({ queryKey: keys.brSystems(brId), queryFn: () => brApi.systems(brId),
    enabled: Boolean(brId) && brSystemsOn });
  const frsQ = useQuery({ queryKey: keys.brFrs(brId), queryFn: () => frApi.ofBr(brId), enabled: Boolean(brId) && frsOn });
  const flowsQ = useQuery({ queryKey: [...keys.node(nodeId), 'flows'], queryFn: () => bfcApi.flows(nodeId),
    enabled: partiesOn });
  const partiesQ = useQuery({ queryKey: keys.parties(projectId), queryFn: () => partyApi.list(projectId),
    enabled: partiesOn });
  const appsQ = useQuery({ queryKey: keys.appLinksOf('step', nodeId), queryFn: () => bfcApi.apps(nodeId),
    enabled: systemsOn });
  // still loading: no count and no "None yet", which would read as real data
  const list = (q, name) => (q.data ? { count: q.data.length, summary: listSummary(q.data.map(name)) }
    : { count: null, summary: '' });
  return {
    brSystems: br?.no_system_needed && brSystemsQ.data?.length === 0
      ? { count: 0, summary: t('requirements.systems.noSystem') } : list(brSystemsQ, (s) => s.application_name),
    frs: list(frsQ, (f) => `${f.fr_number} ${f.fr_name}`),
    parties: { count: (flowsQ.data ?? []).length, summary: listSummary([...new Set((flowsQ.data ?? []).map((f) => (partiesQ.data ?? [])
      .find((p) => p.external_entity_id === f.external_entity_id)?.ext_name).filter(Boolean))]) },
    systems: list(appsQ, (a) => a.application_name),
    description: (purpose) => firstLine(purpose) || t('processes.sec.descriptionEmpty'),
  };
}
