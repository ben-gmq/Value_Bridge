import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Fade, Link, Typography } from '@mui/material';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import CheckRounded from '@mui/icons-material/CheckRounded';
import { bfcApi, brApi, dfdApi, orgApi, partyApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { useCodes } from '../../app/useCodes';
import { Code, FactTile, GroupHeader, SectionLabel } from '../../components/kit';
import { t } from '../../i18n/t';
import { FORM_SAVE, RaciPanel } from './chartKit';
import { PerformerPanel, TriggerPanel, usePerformerText } from './StepDfd';
import { OtherStarts, StepData, StepDataNotOnBr, StepFlows, stepKey, useEntities, useOtherStarts } from './StepSections';
import { BrRaci } from '../requirements/BrRaci';
import { CrudGrid, brDataKey } from '../requirements/CrudGrid';
import { DfdMark } from './DfdLight';
import { AfterStep } from './AfterStep';
import { isHidden } from '../../app/launchScope';

const SINGLE = ['ACCOUNTABLE'];      // services/raci.py SINGLE — the one Accountable, named by behaviour (law 5)

/** A brief ✓ after any immediate save (a link, a tick, a role) — never after the Save button's form saves. */
export function useSavedFlash() {
  const qc = useQueryClient();
  const [on, setOn] = useState(false);
  const timer = useRef(null);
  useEffect(() => {
    const off = qc.getMutationCache().subscribe((e) => {
      if (e.type !== 'updated' || e.action?.type !== 'success') return;
      if (e.mutation?.options?.mutationKey?.[0] === FORM_SAVE) return;
      setOn(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setOn(false), 1600);
    });
    return () => { off(); clearTimeout(timer.current); };
  }, [qc]);
  return on;
}

/** The one Accountable and the count of the other codes, from the same list the editor shows. */
function useRaciFact(projectId, queryKey, list, enabled) {
  const { codes } = useCodes(enabled ? projectId : null, 'RACI_TYPE');      // no code fetch while RACI is hidden
  const q = useQuery({ queryKey, queryFn: list, enabled });
  const rolesQ = useQuery({ queryKey: keys.roles(projectId), queryFn: () => orgApi.roles(projectId), enabled });
  return useMemo(() => {
    const rows = q.data ?? [];
    // Branch on the row's behaviour (law 5), never on a code; the codes only label the counts.
    const a = rows.find((r) => SINGLE.includes(r.raci_behaviour));
    const role = a && (rolesQ.data ?? []).find((r) => r.org_role_id === a.org_role_id);
    const counts = codes.filter((c) => !SINGLE.includes(c.behaviour_code))
      .map((c) => [c.label, rows.filter((r) => r.raci_code === c.code).length]).filter(([, n]) => n > 0);
    return { name: a ? (role?.org_role_name ?? t('processes.run.unknownRole')) : null,
      note: counts.length ? counts.map(([label, n]) => `${n} ${label}`).join(' · ') : t('processes.run.noOthers'),
      loading: q.isLoading };
  }, [q.data, q.isLoading, rolesQ.data, codes]);
}

/** Entities in and out of the step. The tile counts the step's own I/O — the one record (D-24) that the DFD, the
 * readiness tick and "Started by" read, so all four agree (10f, critique P2). A to-be process edits them through its
 * requirement's CRUD; step rows the CRUD does not hold (an external flow, a chart copy — DR 10d-4) are named apart as
 * "n not on the requirement yet", the rows the editor lists under "Recorded on the DFD". Nothing stored changes. */
function useDataFact(nodeId, br) {
  const stepQ = useQuery({ queryKey: stepKey(nodeId, 'data'), queryFn: () => bfcApi.stepData(nodeId) });
  const brQ = useQuery({ queryKey: br ? brDataKey(br.br_id) : ['none'], queryFn: () => brApi.data(br.br_id), enabled: Boolean(br) });
  const stepRows = stepQ.data ?? [];
  const brRows = br ? brQ.data ?? [] : [];
  const count = (d) => new Set(stepRows.filter((r) => r.direction === d).map((r) => r.data_entity_id)).size;
  const onBr = new Set(brRows.map((r) => `${r.data_entity_id}:${r.direction}`));
  const dfdOnly = br ? stepRows.filter((r) => !onBr.has(`${r.data_entity_id}:${r.direction}`)).length : 0;
  return { inN: count('I'), outN: count('O'), dfdOnly, loading: stepQ.isLoading || (Boolean(br) && brQ.isLoading), brRows: brQ.data };
}

/** One data entity a line, its DE- number first: the Input and Output data boxes (UF-1, L5-3). */
const entityLines = (a) => a.map((e) => (
  <Box key={e.id} component="span" sx={{ display: 'block', '& + &': { mt: 0.75 } }}>
    {e.number && <Code tone="teal" sx={{ fontSize: 12.5, display: 'block' }}>{e.number}</Code>}{e.name}</Box>));

/** At most three names, then "+n" — a tile shows what is linked before anyone opens it (Ben 2026-11-17). */
const nameList = (a) => (a.length <= 3 ? a.join(', ') : `${a.slice(0, 3).join(', ')} +${a.length - 3}`);

/** The step's input and output data entities, apart (PS-8: input / output is the one record, D-24). */
function useIoNames(projectId, nodeId) {
  const stepQ = useQuery({ queryKey: stepKey(nodeId, 'data'), queryFn: () => bfcApi.stepData(nodeId) });
  const { byId } = useEntities(projectId);
  const side = (d) => [...new Set((stepQ.data ?? []).filter((r) => r.direction === d).map((r) => r.data_entity_id))]
    .map((id) => ({ id, number: byId.get(id)?.de_number, name: byId.get(id)?.de_name ?? `#${id}` }));
  return { ins: side('I'), outs: side('O'), loading: stepQ.isLoading };
}

/** The outside parties this step exchanges data with, by name — the same rows the parties editor lists. */
function usePartyNames(projectId, nodeId, enabled) {
  const flowsQ = useQuery({ queryKey: stepKey(nodeId, 'flows'), queryFn: () => bfcApi.flows(nodeId), enabled });
  const partiesQ = useQuery({ queryKey: keys.parties(projectId), queryFn: () => partyApi.list(projectId), enabled });
  const byId = new Map((partiesQ.data ?? []).map((p) => [p.external_entity_id, p]));
  const names = [...new Set((flowsQ.data ?? []).map((f) => byId.get(f.external_entity_id)?.ext_name ?? `#${f.external_entity_id}`))];
  return { names, loading: flowsQ.isLoading };
}

/**
 * The processes before and after this one, read from the data they share (Ben 2026-11-17): a process that writes
 * what this one reads comes before it; one that reads what this one writes comes after. Read from the parent box's
 * DFD — its own flows, plus its boundary stubs for writers and readers elsewhere in the chart — so it agrees with the
 * diagram. Nothing is stored: it changes only when the input / output data changes. The cases of a condition
 * (`decision`, CS-1) join them, each with its answer.
 */
function useNeighbours(projectId, node, enabled, decision) {
  const parentId = node.parent_bfc_node_id;
  const q = useQuery({ queryKey: keys.dfdGraph(projectId, parentId), queryFn: () => dfdApi.graph(parentId),
    enabled: enabled && parentId != null });
  const me = node.bfc_node_id;
  return useMemo(() => {
    const g = q.data;
    if (!g) return null;
    // every flow that carries an entity: one exchanged with an outside party is drawn EXTERNAL, yet is step I/O too
    const store = g.flows.filter((f) => f.data_entity_id != null);
    const mine = (d) => new Set(store.filter((f) => f.bfc_node_id === me && f.direction === d).map((f) => f.data_entity_id));
    const ins = mine('I');
    const outs = mine('O');
    const procs = new Map(g.processes.map((p) => [p.bfc_node_id, p]));
    const deName = new Map(g.stores.map((s) => [s.data_entity_id, s.de_name]));
    const before = new Map();
    const after = new Map();
    const add = (m, ref, de, when) => {
      if (!ref || ref.bfc_node_id === me) return;
      const e = m.get(ref.bfc_node_id) ?? { ref, des: new Set(), when: [] };
      if (de != null) e.des.add(de);
      if (when) e.when.push(when);
      m.set(ref.bfc_node_id, e);
    };
    for (const f of store) {
      if (f.direction === 'O' && ins.has(f.data_entity_id)) add(before, procs.get(f.bfc_node_id), f.data_entity_id);
      if (f.direction === 'I' && outs.has(f.data_entity_id)) add(after, procs.get(f.bfc_node_id), f.data_entity_id);
    }
    for (const b of g.boundary?.in ?? []) if (ins.has(b.data_entity_id)) add(before, b, b.data_entity_id);
    for (const b of g.boundary?.out ?? []) if (outs.has(b.data_entity_id)) add(after, b, b.data_entity_id);
    for (const c of decision?.comes_from ?? []) add(before, c.from_node, null, { answer: c.case_label, question: c.question });
    for (const c of decision?.cases ?? []) add(after, c.next_node, null, { answer: c.case_label, question: decision.question });
    const list = (m) => [...m.values()].map((e) => ({ ...e.ref, when: e.when, via: [...e.des].map((d) => deName.get(d) ?? `#${d}`).join(', ') }))
      .sort((a, b) => a.hier_code.localeCompare(b.hier_code, undefined, { numeric: true }));
    return { before: list(before), after: list(after) };
  }, [q.data, me, decision]);
}

function NeighbourList({ projectId, title, items, empty }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75, minWidth: 0 }}>
      <SectionLabel>{title}</SectionLabel>
      {items.length === 0
        ? <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{empty}</Typography>
        : items.map((p) => (
          <Box key={p.bfc_node_id} sx={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
            <Link component={RouterLink} to={links.node(projectId, p.bfc_node_id, p.bfc_set_code)} underline="hover"
              sx={{ fontSize: 13.5, display: 'flex', gap: 0.75, alignItems: 'baseline', minWidth: 0 }}>
              <Code sx={{ fontSize: 12 }}>{p.hier_code}</Code>
              <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.node_name}</Box>
            </Link>
            {p.when.map((w, i) => (
              <Typography key={i} sx={{ fontSize: 12, color: 'text.secondary', overflowWrap: 'anywhere' }}>{t('processes.run.when', w)}</Typography>))}
            {p.via && <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{t('processes.run.via', { names: p.via })}</Typography>}
          </Box>))}
    </Box>
  );
}

/** "Started by": the time/event triggers first, then the other starts (input data, inbound parties — D-49, 10c),
 * so the tile is empty only when nothing at all starts the process — the same test as the light's STARTED mark. */
function useTriggerFact(projectId, nodeId, enabled) {
  const q = useQuery({ queryKey: keys.stepTriggers(nodeId), queryFn: () => bfcApi.triggers(nodeId), enabled });
  const others = useOtherStarts(projectId, nodeId, enabled);
  const names = [...(q.data ?? []).map((r) => r.trigger_row.trigger_name),
    ...others.items.map((i) => `${t(`processes.starts.kind.${i.kind}`)} · ${i.label}`)];
  return { first: names[0] ?? null, more: names.length - 1, triggers: (q.data ?? []).length, loading: q.isLoading || others.loading };
}

/**
 * The facts a consultant sets after the requirement (D-63), each saving as you go: trigger, external parties and
 * performer, short tiles in one row under no heading (HR-1, HR-2), that open the existing editors full width below, one at
 * a time. The performer shows and edits whatever the
 * DFD setting (S10c-2, Ben 2026-10-14); the trigger only where the chart's DFD is on. D-64: a to-be process has one RACI — its
 * requirement's — and its data is the CRUD grid; an as-is process keeps the step's roles and data.
 * UF-1: above it, Input | `description` | Output lead the panel, with the diagram one click from their heading.
 */
export function HowItRuns({ projectId, node, br, brEditable, editable, dfdOn, dfd, after, onDraftChange, description }) {
  const asIs = node.bfc_set_code === 'AS_IS';
  const nodeId = node.bfc_node_id;
  const hasBr = !asIs && Boolean(br);
  const [open, setOpen] = useState(null);
  // SP-1 (Ben, 2026-10-14): one save model — every editor here saves as it changes, so Done only closes.
  // Editors stay mounted once opened (hidden when closed); the only draft left is a performer (AI) or trigger
  // name still being typed, which saves on Enter or blur and which the panel's leave guard counts (DR 10d-2).
  const [mounted, setMounted] = useState(() => new Set());
  const [drafts, setDrafts] = useState({});
  const draftSetter = useCallback((key) => (v) => setDrafts((d) => (Boolean(d[key]) === v ? d : { ...d, [key]: v })), []);
  const onPerformerDraft = useMemo(() => draftSetter('performer'), [draftSetter]);
  const onTriggerDraft = useMemo(() => draftSetter('trigger'), [draftSetter]);
  const anyDraft = Object.values(drafts).some(Boolean);
  useEffect(() => { onDraftChange?.(anyDraft); }, [anyDraft, onDraftChange]);
  const flash = useSavedFlash();
  const performer = usePerformerText(projectId, node);
  const trigger = useTriggerFact(projectId, nodeId, dfdOn);
  const raci = useRaciFact(projectId, hasBr ? [...keys.br(br.br_id), 'roles'] : stepKey(nodeId, 'roles'),
    hasBr ? () => brApi.roles(br.br_id) : () => bfcApi.roles(nodeId), !isHidden('RACI') && (asIs || hasBr));
  const crudOn = !isHidden('BR_CRUD');
  const data = useDataFact(nodeId, crudOn && hasBr ? br : null);
  const io = useIoNames(projectId, nodeId);
  const parties = usePartyNames(projectId, nodeId, dfdOn);
  const neighbours = useNeighbours(projectId, node, dfdOn, after.data);
  const factsEditable = hasBr ? brEditable : editable;
  const dataEmpty = !data.loading && data.inN + data.outN + data.dfdOnly === 0;
  // DF-1: the server counts the input as met by a trigger; say so instead of a tick above an empty box (L5-3)
  const triggerInstead = Boolean(dfd?.rule?.includes('DATA_IN')) && !dfd.missing.includes('DATA_IN') && !io.loading && io.ins.length === 0;
  const emptyText = t(factsEditable ? 'processes.run.notSetSet' : 'processes.run.notSet');

  const tiles = [
    // D-69: one STARTED mark on "Started by" (a trigger, a data input or an inbound party all meet it — DR13-D1)
    dfdOn && { key: 'trigger', label: t('processes.run.trigger'), mark: <DfdMark dfd={dfd} element="STARTED" />, value: trigger.first,
      note: trigger.more > 0 ? t('processes.run.more', { n: trigger.more }) : null, empty: !trigger.loading && !trigger.first,
      editor: (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, minWidth: 0 }}>
          <TriggerPanel projectId={projectId} node={node} disabled={!editable} onDraftChange={onTriggerDraft} />
          <OtherStarts projectId={projectId} node={node} triggerCount={trigger.triggers} />
        </Box>) },
    // Ben 2026-11-17: outside parties sit with the other facts, not in a section at the bottom
    dfdOn && { key: 'parties', label: t('processes.sec.parties'), value: nameList(parties.names),
      empty: !parties.loading && parties.names.length === 0,
      editor: <StepFlows projectId={projectId} node={node} disabled={!editable} bare /> },
    // S10c-2: the performer shows and saves whatever the DFD setting; triggers stay with the DFD
    { key: 'performer', label: t('processes.run.performer'), value: performer.text,
      empty: !node.performer_kind, emptyText: t(editable ? 'processes.run.notAssignedSet' : 'processes.run.notAssigned'),
      editor: <PerformerPanel projectId={projectId} node={node} disabled={!editable} onDraftChange={onPerformerDraft} /> },
    !isHidden('RACI') && (asIs || hasBr) && { key: 'accountable', label: t('processes.run.accountable'), value: raci.name, note: raci.note,
      empty: !raci.loading && !raci.name,
      editor: hasBr ? <BrRaci projectId={projectId} br={br} disabled={!brEditable} />
        : <RaciPanel projectId={projectId} queryKey={stepKey(nodeId, 'roles')} disabled={!editable}
            list={() => bfcApi.roles(nodeId)} link={(body) => bfcApi.linkRole(nodeId, body)}
            unlink={(id, rv) => bfcApi.unlinkRole(nodeId, id, rv)} linkId="bfc_node_org_role_id" single={SINGLE} /> },
    // D-69 / D-70: the marks follow the chart's rule — DATA_IN on the tile's "in" half, DATA_OUT on its "out" half,
    // ORDER (joined to another process through its data) on "Linked processes" below (L5-3); an element off the rule
    // has no mark (B7)
    // Ben 2026-11-17: input and output apart, by name, before any click; both open the same input / output editor
    !crudOn && (asIs || hasBr) && { key: 'dataIn', ipo: true, label: t('processes.run.dataInTitle'),
      mark: triggerInstead ? null : <DfdMark dfd={dfd} element="DATA_IN" />, entities: io.ins,
      emptyText: triggerInstead ? t('processes.run.triggerInstead') : undefined, empty: !io.loading && io.ins.length === 0,
      editor: <StepData projectId={projectId} node={node} disabled={!editable} /> },
    !crudOn && (asIs || hasBr) && { key: 'dataOut', ipo: true, label: t('processes.run.dataOutTitle'),
      mark: <DfdMark dfd={dfd} element="DATA_OUT" />, entities: io.outs, empty: !io.loading && io.outs.length === 0,
      editor: <StepData projectId={projectId} node={node} disabled={!editable} /> },
    crudOn && (asIs || hasBr) && { key: 'data', label: t('processes.run.data'),
      mark: dataEmpty ? <>{['DATA_IN', 'DATA_OUT', 'ORDER'].map((e) => <DfdMark key={e} dfd={dfd} element={e} named />)}</> : null,
      value: <>{t('processes.run.dataIn', { n: data.inN })} <DfdMark dfd={dfd} element="DATA_IN" />
        {' · '}{t('processes.run.dataOut', { n: data.outN })} <DfdMark dfd={dfd} element="DATA_OUT" />
        {' '}<DfdMark dfd={dfd} element="ORDER" /></>,
      note: crudOn && data.dfdOnly > 0 ? t('processes.run.dfdOnlyCount', { n: data.dfdOnly }) : null,
      empty: dataEmpty,
      // PS-8: with the CRUD grid hidden, every process edits its own input / output — the one record (D-24)
      editor: crudOn && hasBr ? (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
          <CrudGrid projectId={projectId} br={br} disabled={!brEditable}
            emptyText={data.dfdOnly > 0 ? t('processes.run.noBrDataButDfd') : undefined} />
          <StepDataNotOnBr projectId={projectId} node={node} brRows={data.brRows} />
        </Box>)
        : <StepData projectId={projectId} node={node} disabled={!editable} /> },
  ].filter(Boolean);
  const current = tiles.find((x) => x.key === open);
  const editorId = (key) => `run-editor-${nodeId}-${key}`;
  const toggle = (key) => {
    setOpen(open === key ? null : key);
    setMounted((m) => (m.has(key) ? m : new Set([...m, key])));
  };

  const tile = (x) => (
    <FactTile key={x.key} label={x.mark ? <>{x.label}{x.mark}</> : x.label} value={x.value} empty={x.empty} emptyText={x.emptyText ?? emptyText}
      note={drafts[x.key] && open !== x.key ? t('processes.run.draft') : x.note}
      selected={open === x.key} controls={mounted.has(x.key) ? editorId(x.key) : undefined} onClick={() => toggle(x.key)}
      lines={4} sx={{ minHeight: 56, px: 1.5, py: 1, gap: 0.25 }} />
  );
  // The ✓ of a save made here: beside Done while an editor is open, else at the panel's first heading.
  const savedMark = (
    <Fade in={flash} timeout={{ enter: 120, exit: 400 }}>
      <Box component="span" role="status" sx={(th) => ({ display: 'inline-flex', alignItems: 'center', gap: 0.5,
        fontSize: 12.5, fontWeight: 600, color: th.vars.palette.status.ok })}>
        <CheckRounded sx={{ fontSize: 16 }} />{t('processes.run.saved')}
      </Box>
    </Fade>
  );
  // L5-2: the heading stands above the box, as the description's does, so the three boxes start and end level.
  const ioBox = (x) => { const none = x.emptyText ?? emptyText; return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75, minWidth: 0 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minHeight: 22, fontSize: 13, fontWeight: 600, color: 'text.secondary',
        whiteSpace: 'nowrap' }}>{x.label}{x.mark}</Box>
      <FactTile ariaLabel={`${x.label}: ${x.empty ? none : x.entities.map((e) => e.name).join(', ')}`} value={entityLines(x.entities)}
        empty={x.empty} emptyText={none} lines={36} selected={open === x.key} controls={mounted.has(x.key) ? editorId(x.key) : undefined}
        onClick={() => toggle(x.key)} sx={{ flex: '1 1 auto', outlineOffset: '-1px' }} />
    </Box>
  ); };
  const editors = (list) => list.filter((x) => mounted.has(x.key)).map((x) => (
    <Box key={x.key} id={editorId(x.key)} role="region" aria-label={x.label} hidden={current?.key !== x.key}
      sx={(th) => ({ display: current?.key === x.key ? 'flex' : 'none', flexDirection: 'column', gap: 1.5, p: 2,
        borderRadius: '14px', border: `1px solid ${th.vars.palette.brand.ftcViolet}`,
        bgcolor: th.vars.palette.background.paper, minWidth: 0 })}>
      {x.editor}
      {factsEditable && (
        <Box sx={{ alignSelf: 'flex-end', display: 'flex', alignItems: 'center', gap: 1.5 }}>
          {current?.key === x.key && savedMark}
          <Button size="small" variant="outlined" onClick={() => setOpen(null)}>{t('processes.run.done')}</Button>
        </Box>)}
    </Box>
  ));
  const input = tiles.find((x) => x.key === 'dataIn');
  const output = tiles.find((x) => x.key === 'dataOut');
  const facts = tiles.filter((x) => !x.ipo);

  return (
    <>
    <Box component="section" aria-labelledby={`ipo-title-${nodeId}`} sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
      {/* The DFD draws itself from these facts (D-31); the button opens the diagram of the box this process sits in */}
      <GroupHeader id={`ipo-title-${nodeId}`} info={`${t('processes.ipo.info')} ${t('processes.run.info')}`}
        action={(
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            {!current && savedMark}
            {dfdOn && node.parent_bfc_node_id != null && (
              <Button size="small" variant="outlined" startIcon={<AccountTreeOutlined />} component={RouterLink}
                to={links.dfd(projectId, node.parent_bfc_node_id)}>{t('processes.run.openDfd')}</Button>)}
          </Box>)}>
        {t('processes.ipo.title')}
      </GroupHeader>
      <Box sx={{ containerType: 'inline-size' }}>
        <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'minmax(0,1fr)', alignItems: 'stretch',
          ...(input && output ? { '@container (min-width: 680px)': { gridTemplateColumns: 'minmax(0,1fr) minmax(0,2fr) minmax(0,1fr)' } } : {}) }}>
          {input && ioBox(input)}
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>{description}</Box>
          {output && ioBox(output)}
        </Box>
      </Box>
      {editors(tiles.filter((x) => x.ipo))}
    </Box>
    {facts.length > 0 && <Box component="section" aria-label={facts.map((x) => x.label).join(', ')}
      sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
      <Box sx={{ containerType: 'inline-size' }}>
        <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: 'minmax(0,1fr)',
          '@container (min-width: 380px)': { gridTemplateColumns: `repeat(${Math.max(3, facts.length)}, minmax(0,1fr))` } }}>
          {facts.map(tile)}
        </Box>
      </Box>
      {/* The open tile's editor stands right under its row, before the linked processes */}
      {editors(facts)}
      {dfdOn && node.is_active && <AfterStep projectId={projectId} node={node} ed={after} editable={editable} />}
      {neighbours && (
        <Box sx={{ containerType: 'inline-size', pt: 0.5 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minHeight: 28, fontSize: 13, fontWeight: 600, color: 'text.secondary' }}>
            {t('processes.run.linked')}<DfdMark dfd={dfd} element="ORDER" /></Box>
          <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'minmax(0,1fr)', pt: 0.5,
            '@container (min-width: 420px)': { gridTemplateColumns: 'repeat(2, minmax(0,1fr))' } }}>
            <NeighbourList projectId={projectId} title={t('processes.run.before')} items={neighbours.before}
              empty={t('processes.run.beforeNone')} />
            <NeighbourList projectId={projectId} title={t('processes.run.after')} items={neighbours.after}
              empty={t('processes.run.afterNone')} />
          </Box>
        </Box>)}
    </Box>}
    </>
  );
}
