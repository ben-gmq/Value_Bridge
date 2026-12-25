import { useMemo, useRef, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Autocomplete, Box, Button, IconButton, Link, TextField, Tooltip, Typography } from '@mui/material';
import AddRounded from '@mui/icons-material/AddRounded';
import ArrowDownwardRounded from '@mui/icons-material/ArrowDownwardRounded';
import ArrowUpwardRounded from '@mui/icons-material/ArrowUpwardRounded';
import CloseRounded from '@mui/icons-material/CloseRounded';
import { errorText, isStale } from '../../api/client';
import { bfcApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { Code, GroupHeader, Segmented } from '../../components/kit';
import { t } from '../../i18n/t';
import { FORM_SAVE, useEditForm } from './chartKit';

// What happens after a process (CS-1…CS-4): always the same, or a question with one case per answer. The server saves the
// condition as a whole, so it waits for the panel's one Save, as typed text does. The numbers are step_decision.py's.
const MIN_CASES = 2;
const MAX_CASES = 20;
const NOT_CHOSEN = '';                   // a case whose next process is still to be chosen; null says "ends here"

const pickDecision = (d) => ({ on: Boolean(d.question), question: d.question ?? '',
  cases: d.cases.map((c) => ({ id: c.bfc_node_case_id, label: c.case_label, next: c.next_node?.bfc_node_id ?? null })) });

/** What a save sends. A case not saved yet has a negative id, which stays in the browser. */
const toBody = (v) => (!v.on ? { question: null, cases: [] } : { question: v.question.trim(),
  cases: v.cases.map((c) => ({ ...(c.id > 0 ? { bfc_node_case_id: c.id } : {}), case_label: c.label.trim(), next_bfc_node_id: c.next })) });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** What is still missing: `question`, and each case's `label` and `next` by the case's id. Empty when it can be saved. */
function gapsIn(v) {
  const out = {};
  if (!v?.on) return out;
  if (!v.question.trim()) out.question = t('processes.after.needQuestion');
  const seen = new Set();
  for (const c of v.cases) {
    const name = c.label.trim().toLowerCase();
    if (!name) out[`label${c.id}`] = t('processes.after.needLabel');
    else if (seen.has(name)) out[`label${c.id}`] = t('processes.after.twice');
    seen.add(name);
    if (c.next === NOT_CHOSEN) out[`next${c.id}`] = t('processes.after.needNext');
  }
  return out;
}

export function useAfterEditor({ projectId, nodeId, enabled }) {
  const qc = useQueryClient();
  const key = keys.stepDecision(nodeId);
  const q = useQuery({ queryKey: key, queryFn: () => bfcApi.decision(nodeId), enabled });
  const form = useEditForm(q.data, pickDecision);
  const [error, setError] = useState('');
  const [tried, setTried] = useState(false);
  const section = useRef(null);
  const newId = useRef(0);
  const v = form.values;
  const body = v && toBody(v);
  const dirty = Boolean(v) && !same(body, toBody(form.base));
  const gaps = gapsIn(v);
  const complete = Object.keys(gaps).length === 0;

  const m = useMutation({
    mutationKey: [FORM_SAVE],
    mutationFn: async () => {
      // The condition shares its process's version, which this panel's other saves raise too. Only a change of the
      // condition itself, made by someone else, stops this save.
      const now = await bfcApi.decision(nodeId);
      if (!same(pickDecision(now), form.base)) {
        qc.setQueryData(key, now);
        throw new Error(t('processes.after.conflict'));
      }
      return bfcApi.setDecision(nodeId, { row_version: now.row_version, ...body });
    },
    onSuccess: (d) => {
      qc.setQueryData(key, d);
      form.saved(d); setError(''); setTried(false);
      qc.invalidateQueries({ queryKey: keys.tree(projectId) });          // the lights: a case starts a process
      qc.invalidateQueries({ queryKey: keys.flows(projectId) });         // every DFD
      return qc.invalidateQueries({ queryKey: ['bfc-node'] });           // this one's version; "comes from" on the others
    },
    onError: (err) => setError(isStale(err) ? t('processes.after.conflict') : errorText(err, err.message)),
  });
  const setCases = (f) => form.set('cases', f(v.cases));
  const blankCase = (label = '') => { newId.current -= 1; return { id: newId.current, label, next: NOT_CHOSEN }; };
  return {
    data: q.data, loadError: q.error, values: v, dirty, busy: m.isPending, error, section,
    gaps: tried ? gaps : {}, refused: dirty && (Boolean(error) || (tried && !complete)),
    setOn: (on) => {
      form.set('on', on);
      if (on && v.cases.length === 0) form.set('cases', [blankCase(t('processes.after.yes')), blankCase(t('processes.after.no'))]);
    },
    setQuestion: (s) => form.set('question', s),
    setCase: (id, change) => setCases((cs) => cs.map((c) => (c.id === id ? { ...c, ...change } : c))),
    add: () => setCases((cs) => [...cs, blankCase()]),
    remove: (id) => setCases((cs) => cs.filter((c) => c.id !== id)),
    move: (i, by) => setCases((cs) => { const out = [...cs]; [out[i], out[i + by]] = [out[i + by], out[i]]; return out; }),
    saveNow: async () => {
      const ok = complete && await m.mutateAsync().then(() => true, () => false);
      if (!ok) { setTried(true); section.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
      return ok;
    },
    // q.data, not the form's own base: after a conflict it is what the other person saved
    discard: () => { if (q.data) form.saved(q.data); setError(''); setTried(false); },
  };
}

const nodeLabel = (n) => `${n.hier_code} ${n.node_name}`;

/** The next process of a case: "Ends here", then the processes beside this one, then the rest of the chart. */
function NextPicker({ id, node, processes, value, onChange, error, disabled, label }) {
  const options = useMemo(() => {
    const own = (p) => p.parent_bfc_node_id === node.parent_bfc_node_id;
    return [{ id: null, text: t('processes.after.endsHere'), group: '' },
      ...processes.filter(own).map((p) => ({ id: p.bfc_node_id, text: nodeLabel(p), group: t('processes.after.groupHere') })),
      ...processes.filter((p) => !own(p)).map((p) => ({ id: p.bfc_node_id, text: nodeLabel(p), group: t('processes.after.groupOther') }))];
  }, [processes, node.parent_bfc_node_id]);
  return (
    <Autocomplete size="small" id={id} options={options} disabled={disabled} disableClearable={value !== NOT_CHOSEN}
      value={value === NOT_CHOSEN ? null : options.find((o) => o.id === value) ?? { id: value, text: `#${value}`, group: '' }}
      groupBy={(o) => o.group} getOptionLabel={(o) => o.text} getOptionKey={(o) => o.id ?? 'end'} isOptionEqualToValue={(a, b) => a.id === b.id}
      onChange={(_, o) => onChange(o ? o.id : NOT_CHOSEN)}
      renderInput={(params) => <TextField {...params} placeholder={t('processes.after.choose')} error={Boolean(error)} helperText={error}
        slotProps={{ ...params.slotProps, htmlInput: { ...(params.slotProps?.htmlInput ?? params.inputProps), 'aria-label': label } }} />} />
  );
}

/** Read only: the question and where each answer leads. */
function CaseList({ projectId, data }) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75 }}>
      <Typography sx={{ fontSize: 14.5, fontWeight: 600, overflowWrap: 'anywhere' }}>{data.question}</Typography>
      {data.cases.map((c) => (
        <Typography key={c.bfc_node_case_id} component="div" sx={{ fontSize: 13.5, overflowWrap: 'anywhere' }}>
          <Box component="span" sx={{ fontWeight: 600 }}>{c.case_label}</Box>{' → '}
          {c.next_node ? (
            <Link component={RouterLink} underline="hover" to={links.node(projectId, c.next_node.bfc_node_id, c.next_node.bfc_set_code)}>
              <Code sx={{ fontSize: 12 }}>{c.next_node.hier_code}</Code> {c.next_node.node_name}</Link>
          ) : t('processes.after.endsHere')}
        </Typography>))}
    </Box>
  );
}

export function AfterStep({ projectId, node, ed, editable }) {
  const treeQ = useQuery({ queryKey: [...keys.tree(projectId), { retired: false, set: node.bfc_set_code }],
    queryFn: () => bfcApi.tree(projectId, false, node.bfc_set_code), enabled: editable });
  const processes = useMemo(() => (treeQ.data ?? []).filter((n) => n.is_process && n.bfc_node_id !== node.bfc_node_id), [treeQ.data, node.bfc_node_id]);
  const v = ed.values;
  if (ed.loadError) return <Alert severity="error">{errorText(ed.loadError)}</Alert>;
  if (!v) return null;
  const id = `after-${node.bfc_node_id}`;
  const quiet = { fontSize: 13, color: 'text.secondary' };
  const always = <Typography sx={quiet}>{t('processes.after.alwaysHelp')}</Typography>;
  const cols = 'minmax(0,1fr) minmax(0,2fr) 96px';
  return (
    <Box component="section" ref={ed.section} aria-labelledby={id} sx={{ display: 'flex', flexDirection: 'column', gap: 1.25, scrollMarginTop: 120, scrollMarginBottom: 80 }}>
      <GroupHeader id={id} info={t('processes.after.info')}>{t('processes.after.title')}</GroupHeader>
      {!editable && (ed.data.question ? <CaseList projectId={projectId} data={ed.data} /> : always)}
      {editable && (
        <>
          <Segmented size="sm" label={t('processes.after.title')} value={v.on} onChange={ed.setOn}
            options={[{ value: false, label: t('processes.after.always') }, { value: true, label: t('processes.after.depends') }]} />
          {ed.error && <Alert severity="error" sx={{ whiteSpace: 'pre-wrap' }}>{ed.error}</Alert>}
          {!v.on && (ed.data.question ? <Alert severity="warning">{t('processes.after.willRemove', { question: ed.data.question })}</Alert> : always)}
          {v.on && (
            <Box sx={(th) => ({ display: 'flex', flexDirection: 'column', gap: 1.5, p: 2, borderRadius: '14px',
              border: `1px solid ${th.vars.palette.divider}`, containerType: 'inline-size' })}>
              <TextField size="small" fullWidth id={`${id}-question`} label={t('processes.after.question')} value={v.question} disabled={ed.busy}
                placeholder={t('processes.after.questionExample')} error={Boolean(ed.gaps.question)} helperText={ed.gaps.question}
                onChange={(e) => ed.setQuestion(e.target.value)} slotProps={{ htmlInput: { maxLength: 200 } }} />
              <Box aria-hidden sx={{ display: 'none', gap: 1, gridTemplateColumns: cols, ...quiet, fontWeight: 600, mb: -0.75,
                '@container (min-width: 480px)': { display: 'grid' } }}>
                <span>{t('processes.after.answer')}</span><span>{t('processes.after.next')}</span></Box>
              {v.cases.map((c, i) => {
                const n = i + 1;
                return (
                  <Box key={c.id} role="group" aria-label={t('processes.after.caseN', { n })} sx={{ display: 'grid', gap: 1, alignItems: 'start',
                    gridTemplateColumns: 'minmax(0,1fr) 96px', '@container (min-width: 480px)': { gridTemplateColumns: cols } }}>
                    <TextField size="small" id={`${id}-label-${i}`} value={c.label} disabled={ed.busy}
                      error={Boolean(ed.gaps[`label${c.id}`])} helperText={ed.gaps[`label${c.id}`]}
                      onChange={(e) => ed.setCase(c.id, { label: e.target.value })}
                      slotProps={{ htmlInput: { maxLength: 200, 'aria-label': t('processes.after.answerN', { n }) } }} />
                    <Box sx={{ gridColumn: '1 / -1', gridRow: 2, '@container (min-width: 480px)': { gridColumn: 'auto', gridRow: 'auto' } }}>
                      <NextPicker id={`${id}-next-${i}`} node={node} processes={processes} value={c.next} disabled={ed.busy}
                        label={t('processes.after.nextN', { n })} error={ed.gaps[`next${c.id}`]} onChange={(next) => ed.setCase(c.id, { next })} />
                    </Box>
                    <Box sx={{ display: 'flex', height: 40, alignItems: 'center' }}>
                      {[['up', ArrowUpwardRounded, i === 0, () => ed.move(i, -1)],
                        ['down', ArrowDownwardRounded, i === v.cases.length - 1, () => ed.move(i, 1)],
                        ['remove', CloseRounded, v.cases.length <= MIN_CASES, () => ed.remove(c.id)]].map(([k, Icon, off, run]) => (
                          <Tooltip key={k} title={t(k === 'remove' && off ? 'processes.after.minCases' : `processes.after.${k}`)}>
                            <span><IconButton size="small" aria-label={t(`processes.after.${k}N`, { n })} disabled={off || ed.busy} onClick={run}
                              sx={{ width: 32, height: 32 }}><Icon sx={{ fontSize: 18 }} /></IconButton></span>
                          </Tooltip>))}
                    </Box>
                  </Box>
                );
              })}
              <Button size="small" startIcon={<AddRounded />} sx={{ alignSelf: 'flex-start' }} disabled={v.cases.length >= MAX_CASES || ed.busy}
                onClick={ed.add}>{t('processes.after.add')}</Button>
            </Box>)}
        </>)}
    </Box>
  );
}
