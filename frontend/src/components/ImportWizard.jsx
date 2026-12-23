import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
  Radio, RadioGroup, Stack, Table, TableBody, TableCell, TableHead, TablePagination,
  TableRow, TextField, Typography } from '@mui/material';
import DownloadRounded from '@mui/icons-material/DownloadRounded';
import UploadFileRounded from '@mui/icons-material/UploadFileRounded';
import { errorText, isStale } from '../api/client';
import { useBackGuard } from '../app/backGuard';
import { importApi } from '../api/scope';
import { keys } from '../app/links';
import { Steps } from '../features/common/Steps';
import { MONO } from '../theme/theme';
import { Card, Code, SectionLabel, Segmented, Status, Tag, Tile, codeTone } from './kit';
import { t, tOr } from '../i18n/t';

/**
 * The one import wizard (VB law 8, docs/slice4a_spec.md §4 "review (manual)"): choose a target →
 * template or export → pick the .xlsx (read ONCE into memory, 4a-R16) → upload → read the preview
 * → fix in Excel and re-upload as often as needed (each upload is a new batch) → type the insert
 * count → commit. Everything a target changes lives in IMPORT_TARGETS. Every server text (messages,
 * params, names, cell values) is untrusted and renders as text.
 *
 * A BOOK (`data-model`, S4-12) is one workbook run as two batches in sequence: the entities sheet
 * (validate → preview → commit), then the fields sheet, validated against the now-live entities.
 * The same in-memory buffer is posted at every step. Before step 1 commits, the fields sheet's
 * file-level checks run (`check`, nothing staged); a file with no entities sheet skips step 1.
 * Once step 1 has committed, the wizard is left only by "Do fields later" (4a-R10), and a failed
 * fields step takes a corrected file to the fields step alone.
 */
const FIELD_COLUMNS = { de_number: 'data.number', de_name: 'data.import.col.deName',
  field_name: 'data.field.name', data_type: 'data.field.type', length: 'data.field.length',
  precision: 'data.field.precision', scale: 'data.field.scale', mandatory: 'data.field.required',
  pk_position: 'data.field.pkOrdinal', ref_de_number: 'data.import.col.refDeNumber',
  ref_de_name: 'data.import.col.refDeName', ref_field_name: 'data.import.col.refFieldName',
  fk_group: 'data.import.col.fkGroup', description: 'data.description', row_token: 'data.import.col.rowToken' };

export const IMPORT_TARGETS = {
  'data-entities': {
    label: 'data.import.target.entities',
    help: 'data.import.target.entitiesHelp',
    // Column codes the server's messages and changes name → the labels the screens already use.
    columns: { de_number: 'data.number', de_name: 'data.name', description: 'data.description',
      business_owner_note: 'data.ownerNote', row_token: 'data.import.col.rowToken' },
    refresh: (p) => [keys.entities(p)],          // what a commit makes stale
  },
  'data-fields': {
    label: 'data.import.target.fields',
    help: 'data.import.target.fieldsHelp',
    columns: FIELD_COLUMNS,
    refresh: (p) => [keys.entities(p), keys.everyEntity()],
  },
  'data-model': {
    label: 'data.import.target.model',
    help: 'data.import.target.modelHelp',
    book: ['data-entities', 'data-fields'],      // template and export only; each step validates one
    columns: FIELD_COLUMNS,
    refresh: (p) => [keys.entities(p), keys.everyEntity()],
  },
  // Slice 1e-a: opened from the business-function chart, the FR and the Issue lists only (§7.1–§7.3).
  'business-requirements': {
    label: 'data.import.target.brs',
    help: 'data.import.target.brsHelp',
    columns: { br_number: 'data.import.col.brNumber', hier_code: 'data.import.col.hierCode',
      step_name: 'data.import.col.stepName', br_statement: 'data.import.col.statement',
      status_code: 'data.import.col.status', row_token: 'data.import.col.rowToken' },
    refresh: (p) => [keys.brs(p)],
  },
  'function-requirements': {
    label: 'data.import.target.frs',
    help: 'data.import.target.frsHelp',
    columns: { fr_number: 'data.import.col.frNumber', fr_name: 'data.name', fr_type_code: 'data.import.col.type',
      complexity_code: 'data.import.col.complexity', system_code: 'data.import.col.system',
      br_numbers: 'data.import.col.brNumbers', br_links_at_export: 'data.import.col.brsAtExport',
      links_added: 'data.import.col.linksAdded', description: 'data.description',
      acceptance_note: 'data.import.col.acceptance', status_code: 'data.import.col.status',
      effort_days: 'data.import.col.effortDays', row_token: 'data.import.col.rowToken' },
    reexport: true,                              // P1: an insert makes the open file stale
    refresh: (p) => [keys.frs(p), ['fr'], keys.frTrace(), keys.appLinks(), keys.applications(p)],
  },
  issues: {
    label: 'data.import.target.issues',
    help: 'data.import.target.issuesHelp',
    columns: { issue_number: 'data.import.col.issueNumber', title: 'data.import.col.title',
      description: 'data.description', issue_type_code: 'data.import.col.type',
      severity_code: 'data.import.col.severity', status_code: 'data.import.col.status',
      raised_by: 'data.import.col.raisedBy', raised_by_org_unit: 'data.import.col.raiserUnit',
      raised_date: 'data.import.col.raisedDate', target_date: 'data.import.col.targetDate',
      br_numbers: 'data.import.col.brNumbers', br_links_at_export: 'data.import.col.brsAtExport',
      links_added: 'data.import.col.linksAdded', row_token: 'data.import.col.rowToken' },
    reexport: true,
    refresh: (p) => [keys.issues(p)],
  },
  // BU-1: the business function chart. A delete is a Y in the file, so every one of the three counts is typed.
  'business-functions': {
    label: 'data.import.target.functions',
    help: 'data.import.target.functionsHelp',
    fileHelp: 'data.import.functions.fileHelp',
    columns: { hier_code: 'data.import.col.hierCode', node_name: 'processes.name', purpose_desc: 'processes.purpose',
      is_process: 'data.import.col.isProcess', data_processing_desc: 'processes.dataProcessing',
      delete: 'data.import.col.delete', row_token: 'data.import.col.rowToken' },
    confirm: { updates: 'data.import.functions.confirmUpdates', updatesLabel: 'data.import.functions.confirmUpdatesLabel',
      retires: 'data.import.functions.confirmRetires', retiresLabel: 'data.import.functions.confirmRetiresLabel' },
    retire: { tile: 'data.import.functions.retireTile', note: 'data.import.functions.retireNote',
      verdict: 'data.import.functions.retireVerdict', will: 'data.import.functions.willDelete',
      filter: 'data.import.functions.filterChanges' },
    committed: 'data.import.functions.committed',
    reexport: 'data.import.functions.reexport',  // any write makes its row in the open file stale
    // a deleted process takes its requirement and that requirement's links with it
    refresh: (p) => [keys.tree(p), keys.brs(p), keys.flows(p), keys.frs(p), keys.applications(p), keys.appLinks(), keys.entities(p),
      keys.triggers(p), keys.frTrace(), keys.volumeSummary(p), keys.issues(p), ['issue'], ['bfc-node'], ['br'], ['fr'],
      keys.everyEntity(), ['reports', String(p)]],
  },
  // Slice 1e-b: a vb-process-flow/2.0 file, opened from a DFD's "Flow file" dialog with its anchor node. The mode —
  // merge or replace — is picked here, never by the file (R2-P3); replace lists every removal and asks for its count.
  'process-flow': {
    label: 'data.import.target.flow',
    help: 'data.import.target.flowHelp',
    json: true,
    columns: { name: 'data.import.col.stepName', description: 'data.description', performer: 'data.import.col.performer',
      br_number: 'data.import.col.brNumber', hier_code: 'data.import.col.hierCode',
      row_version: 'data.import.col.rowVersion', kind: 'data.import.col.type', external: 'data.import.col.party',
      ext_number: 'data.import.col.extNumber' },
    confirm: { updates: 'data.import.flow.confirmUpdates', updatesLabel: 'data.import.flow.confirmUpdatesLabel',
      retires: 'data.import.flow.confirmRetires', retiresLabel: 'data.import.flow.confirmRetiresLabel' },
    committed: 'data.import.flow.committed',
    refresh: (p) => [keys.flows(p), keys.tree(p), keys.brs(p), keys.entities(p), keys.triggers(p), ['bfc-node']],
  },
};

export const DATA_TARGETS = ['data-entities', 'data-fields', 'data-model'];

const MAX_BYTES = 10 * 1024 * 1024;              // the server's ingress cap (§4 validate, step 2)
const MAX_JSON_BYTES = 2 * 1024 * 1024;          // a flow file's cap (§7.12a)
const PAGE = 100;
const STEPS = ['target', 'file', 'review', 'done'];
const BOOK_STEPS = ['target', 'file', 'entities', 'fields', 'done'];
// mockup 08: New purple, Update navy; a flow's removal is a regret-able change, a kept link a caution
const VERDICT_TONE = { INSERT: 'purple', UPDATE: 'navy', MATCH: 'neutral', RETIRE: 'escalate', KEPT: 'caution' };
const ERR_SX = { mb: 2, whiteSpace: 'pre-wrap' };

function fmtSize(n) {
  if (n < 1024) return t('data.import.sizeB', { n });
  if (n < 1024 * 1024) return t('data.import.sizeKb', { n: (n / 1024).toFixed(1) });
  return t('data.import.sizeMb', { n: (n / (1024 * 1024)).toFixed(1) });
}

const colLabel = (cfg, code) => (cfg.columns[code] ? t(cfg.columns[code]) : code);

// One server Msg: translated by code when every placeholder is present, else the English message.
function msgText(m) {
  const vars = { column: m.column, ...(m.params ?? {}) };
  for (const k of Object.keys(vars)) if (vars[k] === null) vars[k] = t('data.import.blank');
  return tOr(`data.import.msg.${m.code}`, vars, m.message);
}

function MsgList({ msgs, cfg, color, prefix = true }) {
  if (!msgs?.length) return null;
  return (
    <Box component="ul" sx={{ m: 0, pl: 2 }}>
      {msgs.map((m, i) => (
        <Typography component="li" key={`${m.code}:${m.column}:${i}`} sx={{ fontSize: 13, color }}>
          {prefix && m.column && <Box component="span" sx={{ fontWeight: 600 }}>{t('data.import.colPrefix', { column: colLabel(cfg, m.column) })}</Box>}
          {msgText(m)}
        </Typography>
      ))}
    </Box>
  );
}

function Value({ v }) {
  if (v === null || v === undefined || v === '') {
    return <Box component="span" sx={{ color: 'text.secondary', fontStyle: 'italic' }}>{t('data.import.blank')}</Box>;
  }
  if (typeof v === 'boolean') return <Box component="span">{t(v ? 'data.import.yes' : 'data.import.no')}</Box>;
  return <Box component="span" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{String(v)}</Box>;
}

function Changes({ row, cfg }) {
  if (row.target_label) {                        // a RETIRE or KEPT row: what it acts on
    const also = row.resolved?.also_removed;
    return (
      <>
        <Typography sx={{ fontSize: 13 }}>
          {t(row.verdict === 'RETIRE' ? (cfg.retire?.will ?? 'data.import.flow.willRemove') : 'data.import.flow.kept', { what: row.target_label })}
        </Typography>
        {also?.length > 0 && (
          <Typography sx={{ fontSize: 13, color: 'text.secondary', mt: 0.5, wordBreak: 'break-word' }}>
            {t('data.import.functions.alsoRemoved', { names: also.join('; ') })}
          </Typography>)}
      </>
    );
  }
  if (!row.changes?.length) {
    return row.verdict === 'MATCH'
      ? <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('data.import.noChange')}</Typography> : null;
  }
  return row.changes.map((c) => (
    <Box key={c.column} sx={{ fontSize: 13, mb: 0.5 }}>
      <Box component="span" sx={{ color: 'text.secondary' }}>{t('data.import.colPrefix', { column: colLabel(cfg, c.column) })}</Box>
      {row.verdict === 'INSERT' ? <Value v={c.after} /> : (
        <>
          <Box component="span" sx={{ color: 'brand.muted', textDecoration: 'line-through' }}><Value v={c.before} /></Box>
          <Box component="span" aria-hidden sx={{ color: 'brand.muted', mx: 0.75 }}>{t('data.import.arrow')}</Box>
          {c.cleared
            ? <Tag tone="escalate">{t('data.import.cleared')}</Tag>
            : <Box component="span" sx={{ fontWeight: 500 }}><Value v={c.after} /></Box>}
        </>
      )}
    </Box>
  ));
}

// What a row resolved to (4a-R13: the number and name of a parent or target named by name) and
// the relationship a foreign-key row joins (4a-R1). Server values, rendered as text.
function Resolved({ res }) {
  if (!res) return null;
  const lines = [];
  if (res.under) lines.push(t('data.import.functions.under', { name: res.under }));
  if (res.parent?.by_name) lines.push(t('data.import.resolvedParent', { number: res.parent.de_number, name: res.parent.de_name }));
  if (res.ref?.by_name) lines.push(t('data.import.resolvedRef', { number: res.ref.de_number, name: res.ref.de_name }));
  const rel = res.relationship;
  if (rel) {
    const base = rel.kind === 'existing' ? t('data.import.relExisting', { group: rel.group, to: rel.to })
      : rel.label ? t('data.import.relNewLabel', { label: rel.label, to: rel.to }) : t('data.import.relNew', { to: rel.to });
    lines.push(rel.with?.length ? `${base} ${t('data.import.relWith', { names: rel.with.join(', ') })}` : base);
  }
  return lines.map((l) => <Typography key={l} sx={{ fontSize: 12, color: 'text.secondary', mt: 0.5 }}>{l}</Typography>);
}

function FileInfo({ file }) {
  if (!file) return null;
  return (
    <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>
      {t('data.import.fileInfo', { name: file.name, size: fmtSize(file.size),
        modified: new Date(file.lastModified).toLocaleString() })}
    </Typography>
  );
}

function Preview({ pv, cfg }) {
  const b = pv.batch;
  const [filter, setFilter] = useState(b.error_count ? 'issues' : cfg.retire && b.retire_count ? 'changes'   // a delete is never hidden at first
    : b.warning_count ? 'issues' : 'all');
  const [page, setPage] = useState(0);
  const rows = pv.rows.filter((r) => (filter === 'issues' ? r.errors?.length || r.warnings?.length
    : filter === 'changes' ? r.verdict !== 'MATCH' : true));
  const shown = rows.slice(page * PAGE, (page + 1) * PAGE);
  return (
    <Box>
      <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>
        {cfg.json ? t('data.import.flow.readFrom', { file: b.file_name ?? '', n: b.row_count })
          : t('data.import.readFrom', { file: b.file_name ?? '', sheet: b.sheet_name ?? t('data.none'), n: b.row_count })}
      </Typography>
      <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))' }}>
        <Tile label={t('components.import.rows')} value={b.row_count} />
        <Tile label={t('components.import.new')} value={b.insert_count} note={t('data.import.count.insert')} />
        <Tile label={t('components.import.update')} value={b.update_count} note={t('data.import.count.update')} />
        {(b.import_mode === 'REPLACE' || cfg.retire) && (
          <Tile label={t(cfg.retire?.tile ?? 'data.import.flow.retireTile')} value={b.retire_count} tone={b.retire_count ? 'escalate' : undefined}
            note={t(cfg.retire?.note ?? 'data.import.count.retire')} />)}
        <Tile label={t('components.import.unchanged')} value={b.match_count} note={t('data.import.count.match')} />
        <Tile label={t('components.import.errors')} value={b.error_count} tone={b.error_count ? 'escalate' : undefined}
          note={t('data.import.count.errors')} />
        <Tile label={t('components.import.warnings')} value={b.warning_count} tone={b.warning_count ? 'caution' : undefined} />
      </Box>
      {b.file_warnings?.length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          <Typography sx={{ fontSize: 13, fontWeight: 600, mb: 0.5 }}>{t('data.import.fileWarnings')}</Typography>
          <MsgList msgs={b.file_warnings} cfg={cfg} prefix={false} />
        </Alert>
      )}
      {pv.purged && <Alert severity="info" sx={{ mb: 2 }}>{t('data.import.purged')}</Alert>}
      {!pv.purged && (
        <>
          <Card bodySx={{ px: 0, gap: 1 }} title={null} action={(
            <Segmented size="sm" label={t('data.import.col.verdict')} value={filter}
              onChange={(v) => { setFilter(v); setPage(0); }}
              options={[{ value: 'all', label: t('data.import.filter.all', { n: pv.rows.length }) },
                { value: 'issues', label: t('data.import.filter.issues') },
                { value: 'changes', label: t(cfg.retire?.filter ?? 'data.import.filter.changes') }]} />)}>
            <Box sx={{ overflowX: 'auto' }}>
              <Table size="small" sx={{ '& td': { verticalAlign: 'top' } }}>
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ width: cfg.json ? 170 : 64, pl: 2.5 }}>{t(cfg.json ? 'data.import.flow.where' : 'data.import.col.row')}</TableCell>
                    <TableCell sx={{ width: 150 }}>{t('data.import.col.verdict')}</TableCell>
                    <TableCell sx={{ width: 170 }}>{t('data.import.col.key')}</TableCell>
                    <TableCell>{t('data.import.col.changes')}</TableCell>
                    <TableCell sx={{ width: '34%', pr: 2.5 }}>{t('data.import.col.problems')}</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {shown.map((r) => (
                    <TableRow key={r.import_row_id ?? r.sheet_row_no} sx={(th) => (r.is_valid ? {} : { bgcolor: th.vars.palette.status.escalateBg })}>
                      <TableCell sx={{ pl: 2.5, fontFamily: MONO, fontSize: 13, color: 'brand.muted', wordBreak: 'break-all' }}>
                        {r.sheet_row_no ?? r.source_path ?? t('data.import.flow.notInFile')}
                        {r.row_kind && (
                          <Box sx={{ fontFamily: 'inherit', fontSize: 11.5, mt: 0.5 }}>{tOr(`data.import.kind.${r.row_kind}`, {}, r.row_kind)}</Box>)}
                      </TableCell>
                      <TableCell>
                        <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
                          <Tag tone={VERDICT_TONE[r.verdict] ?? 'neutral'}>{t(r.verdict === 'RETIRE' && cfg.retire ? cfg.retire.verdict : `data.import.verdict.${r.verdict}`)}</Tag>
                          {!r.is_valid && <Status tone="escalate" size="sm">{t('data.import.verdict.error')}</Status>}
                        </Stack>
                      </TableCell>
                      <TableCell>
                        {r.business_key
                          ? <Code tone={codeTone(r.business_key)} sx={{ fontSize: 12.5, whiteSpace: 'normal', wordBreak: 'break-word' }}>{r.business_key}</Code>
                          : <Box component="span" sx={{ color: 'text.secondary' }}>{t('data.none')}</Box>}
                        <Resolved res={r.resolved} />
                        {r.br_number && (
                          <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.5 }}>{t('data.import.flow.newBr', { number: r.br_number })}</Typography>)}
                        {r.ext_number && (
                          <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.5 }}>{t('data.import.flow.newBr', { number: r.ext_number })}</Typography>)}
                        {r.source_ref && (
                          <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.5 }}>{t('data.import.flow.sourceRef', { ref: r.source_ref })}</Typography>)}
                      </TableCell>
                      <TableCell><Changes row={r} cfg={cfg} /></TableCell>
                      <TableCell sx={{ pr: 2.5 }}>
                        <MsgList msgs={r.errors} cfg={cfg} color="status.escalate" />
                        <MsgList msgs={r.warnings} cfg={cfg} color="status.caution" />
                      </TableCell>
                    </TableRow>
                  ))}
                  {!shown.length && (
                    <TableRow><TableCell colSpan={5} sx={{ pl: 2.5, color: 'text.secondary' }}>{t('data.import.noRows')}</TableCell></TableRow>)}
                </TableBody>
              </Table>
            </Box>
            {rows.length > PAGE && (
              <TablePagination component="div" count={rows.length} page={page} rowsPerPage={PAGE}
                rowsPerPageOptions={[PAGE]} onPageChange={(_e, p) => setPage(p)} />)}
          </Card>
        </>
      )}
    </Box>
  );
}

// A refused upload: the server's file-level message where it sent one, else what the status means.
function uploadError(err) {
  const s = err?.response?.status;
  if (s === 413) return t('data.import.tooBig');
  if (s === 415) return t('data.import.wrongType');
  if (s === 429) return errorText(err, t('data.import.busy'));
  return errorText(err, t(s === 422 ? 'data.import.invalidFile' : 'data.import.uploadFailed'));
}

// `anchor` ({ id, hierCode, name }): the node a flow file is imported under, chosen on screen (R2-P3).
export function ImportWizard({ projectId, targets = Object.keys(IMPORT_TARGETS), initialTarget, anchor, onClose,
  onCommitted }) {
  const qc = useQueryClient();
  const [target, setTarget] = useState(initialTarget ?? targets[0]);
  const cfg = IMPORT_TARGETS[target];
  const isBook = Boolean(cfg.book);
  const [step, setStep] = useState(initialTarget ? 'file' : 'target');
  const [phase, setPhase] = useState(null);        // the target slug the current batch belongs to
  const [file, setFile] = useState(null);          // { name, size, lastModified, buffer } — read once (4a-R16)
  const [batchId, setBatchId] = useState(null);
  const [typed, setTyped] = useState('');
  const [typedUpdates, setTypedUpdates] = useState('');     // a flow's changed steps (FI-7), changed functions (BU-1)
  const [mode, setMode] = useState('merge');                // a flow file's mode, picked here (R2-P3)
  const [typedRetires, setTypedRetires] = useState('');     // a replace-mode flow's removals (§7.2b), deleted functions
  const [done, setDone] = useState(null);          // the COMMITTED BatchHeader (the last step's)
  const [entitiesDone, setEntitiesDone] = useState(null);   // a book's step 1, once committed
  const [skippedEntities, setSkippedEntities] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const pq = useQuery({ queryKey: keys.importPreview(batchId), queryFn: () => importApi.preview(batchId),
    enabled: batchId != null, staleTime: 30_000 });
  const pv = pq.data;
  const b = pv?.batch;
  const phaseCfg = IMPORT_TARGETS[phase] ?? cfg;
  const inEntities = isBook && phase === 'data-entities';
  // 4a-R10: after step 1 commits, the fields are owed until they commit or "Do fields later".
  const fieldsOwed = isBook && entitiesDone != null && step !== 'done';

  useEffect(() => {
    if (!fieldsOwed) return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [fieldsOwed]);

  // VB-007: Back / Forward too. app/backGuard stops the move before React Router sees it; "Do fields later" then
  // goes where the button was taking the user.
  const navigate = useNavigate();
  const [leaveTo, setLeaveTo] = useState(null);
  useBackGuard((target) => {
    if (!fieldsOwed) return false;
    setLeaveTo(target);
    return true;
  });

  const say = (err = '', info = '') => { setError(err); setNotice(info); };

  const dl = useMutation({
    mutationFn: (kind) => importApi[kind](projectId, target),
    onSuccess: (name) => say('', t('data.import.downloaded', { name })),
    onError: (err) => say(errorText(err, t('data.import.downloadFailed'))),
  });

  const pick = async (e) => {
    const f = e.target.files?.[0];
    say();
    if (!f) return;
    try {
      if (cfg.json && !/\.json$/i.test(f.name)) { setFile(null); say(t('data.import.flow.notJson')); return; }
      if (!cfg.json && !/\.xlsx$/i.test(f.name)) { setFile(null); say(t('data.import.notXlsx')); return; }
      if (f.size > (cfg.json ? MAX_JSON_BYTES : MAX_BYTES)) {
        setFile(null);
        say(t(cfg.json ? 'data.import.flow.tooBig' : 'data.import.tooBig'));
        return;
      }
      const buffer = await f.arrayBuffer();
      setFile({ name: f.name, size: f.size, lastModified: f.lastModified, buffer });
    } catch {
      setFile(null);
      say(t('data.import.readFailed'));
    } finally {
      e.target.value = '';                         // the same name can be picked again after an edit
    }
  };

  const staged = (ph, data) => {
    const id = data.batch.import_batch_id;
    qc.setQueryData(keys.importPreview(id), data);
    setPhase(ph);
    setBatchId(id);
    setTyped('');
    setTypedUpdates('');
    setTypedRetires('');
    setStep('review');
  };

  const upload = useMutation({
    mutationFn: async () => {
      if (cfg.json) {
        return { ph: target, data: await importApi.validateFlow(projectId, anchor.id, mode, file.buffer, file.name) };
      }
      if (!isBook) return { ph: target, data: await importApi.validate(projectId, target, file.buffer, file.name) };
      if (entitiesDone) {                          // a corrected file goes to the fields step alone
        return { ph: 'data-fields', data: await importApi.validate(projectId, 'data-fields', file.buffer, file.name) };
      }
      // The fields sheet's file-level checks first, so a sheet that cannot be read is found
      // before any entity is written; then step 1, or straight to fields with no entities sheet.
      const chk = await importApi.check(projectId, 'data-fields', file.buffer, file.name);
      const hasEntities = chk.other_sheets.some((x) => x.target === 'data-entities');
      const ph = hasEntities ? 'data-entities' : 'data-fields';
      return { ph, skipped: !hasEntities, data: await importApi.validate(projectId, ph, file.buffer, file.name) };
    },
    onSuccess: ({ ph, skipped, data }) => {
      if (skipped !== undefined) setSkippedEntities(skipped);
      staged(ph, data);
      say('', skipped ? t('data.import.model.noEntitiesSheet') : '');
    },
    onError: (err) => say(uploadError(err)),
  });

  // Step 2 of a book: the same buffer, validated against the entities step 1 just made live.
  const fieldsStep = useMutation({
    mutationFn: () => importApi.validate(projectId, 'data-fields', file.buffer, file.name),
    onSuccess: (data) => { staged('data-fields', data); say('', t('data.import.model.entitiesCommitted')); },
    onError: (err) => { setBatchId(null); setStep('file'); say(uploadError(err)); },
  });

  const finish = (header, info = '') => {
    qc.setQueryData(keys.importBatch(header.import_batch_id), header);
    for (const k of (phaseCfg.refresh ?? cfg.refresh)(projectId)) qc.invalidateQueries({ queryKey: k });
    onCommitted?.(header);
    if (inEntities) {                              // step 1 done: on to the fields, same file
      setEntitiesDone(header);
      say('', info);
      fieldsStep.mutate();
      return;
    }
    setDone(header);
    say('', info);
    setStep('done');
  };

  const commit = useMutation({
    mutationFn: () => importApi.commit(batchId, { row_version: b.row_version,
      acknowledged_inserts: b.insert_count > 0 ? Number(typed.trim()) : null,
      acknowledged_updates: cfg.confirm && b.update_count > 0 ? Number(typedUpdates.trim()) : null,
      acknowledged_retires: cfg.confirm && b.retire_count > 0 ? Number(typedRetires.trim()) : null }),
    onSuccess: (header) => finish(header),
    onError: async (err) => {
      const s = err?.response?.status;
      if (isStale(err)) { say(t('data.import.stale')); pq.refetch(); return; }
      if (s === 409) {
        // Already committed (here or in another tab) → done; rejected → the preview says why.
        try {
          const h = await importApi.batch(batchId);
          qc.setQueryData(keys.importBatch(batchId), h);
          if (h.status === 'COMMITTED') { finish(h, t('data.import.alreadyCommitted')); return; }
        } catch { /* fall through to the server's message */ }
        say(errorText(err, t('data.import.notCommittable')));
        pq.refetch();
        return;
      }
      if (s === 429) { say(errorText(err, t('data.import.busy'))); return; }
      if (s === 503) { say(errorText(err, t('data.import.retry'))); return; }
      // 422: still VALIDATED (count or errors) or now REJECTED with fresh row errors — re-read either way.
      say(errorText(err, t('data.import.commitFailed')));
      if (s === 422) pq.refetch();
    },
  });

  // Before step 1 commits, a corrected file starts over; after it, it goes to the fields step alone.
  const reupload = () => {
    setFile(null); setBatchId(null); setTyped(''); setTypedUpdates(''); setTypedRetires(''); say(); setStep('file');
  };

  const committable = b && b.status === 'VALIDATED' && b.error_count === 0 && !pv.purged;
  const insertsOk = !b?.insert_count || typed.trim() === String(b.insert_count);
  const askUpdates = Boolean(cfg.confirm && b?.update_count);
  const updatesOk = !askUpdates || typedUpdates.trim() === String(b.update_count);
  const askRetires = Boolean(cfg.confirm && b?.retire_count);
  const retiresOk = !askRetires || typedRetires.trim() === String(b.retire_count);
  const countOk = insertsOk && updatesOk && retiresOk;
  const busy = upload.isPending || commit.isPending || fieldsStep.isPending;
  const steps = isBook ? BOOK_STEPS : STEPS;
  const shownStep = isBook && step === 'review' ? (inEntities ? 'entities' : 'fields')
    : isBook && step === 'file' && entitiesDone ? 'fields' : step;
  const closable = !busy && !fieldsOwed;
  const later = () => { say(); onClose(); };

  return (
    <Dialog open onClose={closable ? onClose : undefined} maxWidth="lg" fullWidth>
      <DialogTitle>{t(isBook ? 'data.import.model.title' : cfg.json ? 'data.import.flow.title' : 'data.import.title')}</DialogTitle>
      <DialogContent>
        <Box sx={{ mb: 3, mt: 1 }}>
          <Steps label={t('components.import.progress')} current={steps.indexOf(shownStep)}
            steps={steps.map((s) => ({ key: s, label: t(`data.import.step.${s}`),
              done: s === 'entities' && (entitiesDone != null || skippedEntities) ? true : undefined,
              note: s === 'entities' && skippedEntities ? t('data.import.model.skipped') : undefined }))} />
        </Box>
        {error && <Alert severity="error" sx={ERR_SX}>{error}</Alert>}
        {notice && <Alert severity="info" sx={ERR_SX}>{notice}</Alert>}
        {fieldsOwed && step !== 'review' && (
          <Alert severity="warning" sx={ERR_SX}>{t('data.import.model.fieldsOwed', { n: entitiesDone.insert_count })}</Alert>)}

        {step === 'target' && (
          <RadioGroup value={target} onChange={(e) => setTarget(e.target.value)}>
            {targets.map((k) => (
              <FormControlLabel key={k} value={k} control={<Radio id={`import-target-${k}`} />} label={(
                <Box>
                  <Typography sx={{ fontWeight: 600 }}>{t(IMPORT_TARGETS[k].label)}</Typography>
                  <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t(IMPORT_TARGETS[k].help)}</Typography>
                </Box>)} sx={{ alignItems: 'flex-start', mb: 1, '& .MuiRadio-root': { pt: 0.5 } }} />
            ))}
          </RadioGroup>
        )}

        {step === 'file' && (
          <Stack spacing={3}>
            {cfg.json && (
              <Box>
                <Typography variant="h6" sx={{ mb: 1 }}>{t('data.import.flow.into', { code: anchor.hierCode, name: anchor.name })}</Typography>
                <Segmented label={t('data.import.flow.mode')} value={mode} onChange={setMode} sx={{ mb: 1.25 }}
                  options={[{ value: 'merge', label: t('data.import.flow.modeMerge') },
                    { value: 'replace', label: t('data.import.flow.modeReplace') }]} />
                <Typography sx={{ fontSize: 13, color: 'text.secondary', whiteSpace: 'pre-wrap' }}>
                  {t(mode === 'replace' ? 'data.import.flow.replaceHelp' : 'data.import.flow.mergeHelp')}
                </Typography>
                {mode === 'replace' && (
                  <Alert severity="warning" sx={{ mt: 1.25, whiteSpace: 'pre-wrap' }}>{t('data.import.flow.replaceWarn')}</Alert>)}
              </Box>
            )}
            {!entitiesDone && !cfg.json && (
              <Box>
                <Typography variant="h6" sx={{ mb: 0.5 }}>{t('data.import.getFile')}</Typography>
                <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>
                  {t(cfg.fileHelp ?? (isBook ? 'data.import.model.getFileHelp' : 'data.import.getFileHelp'))}
                </Typography>
                <Stack direction="row" spacing={1}>
                  <Button variant="outlined" startIcon={<DownloadRounded />} disabled={dl.isPending}
                    onClick={() => { say(); dl.mutate('template'); }}>{t('data.import.template')}</Button>
                  <Button variant="outlined" startIcon={<DownloadRounded />} disabled={dl.isPending}
                    onClick={() => { say(); dl.mutate('export'); }}>{t('data.import.export')}</Button>
                </Stack>
              </Box>
            )}
            <Box>
              <Typography variant="h6" sx={{ mb: 0.5 }}>{t(entitiesDone ? 'data.import.model.pickFields' : 'data.import.pickFile')}</Typography>
              <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>
                {t(entitiesDone ? 'data.import.model.pickFieldsHelp' : cfg.json ? 'data.import.flow.pickHelp' : 'data.import.pickFileHelp')}
              </Typography>
              <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
                <Button component="label" variant="outlined" startIcon={<UploadFileRounded />} disabled={busy}>
                  {t(file ? 'data.import.pickOther' : 'data.import.pick')}
                  <input id="import-file" type="file" hidden onChange={pick}
                    accept={cfg.json ? '.json,application/json'
                      : '.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'} />
                </Button>
                <FileInfo file={file} />
              </Stack>
            </Box>
          </Stack>
        )}

        {step === 'review' && (
          <>
            {file && <Box sx={{ mb: 1 }}><FileInfo file={file} /></Box>}
            {isBook && (
              <Typography sx={{ fontSize: 13.5, fontWeight: 600, mb: 1 }}>
                {t(inEntities ? 'data.import.model.step1' : 'data.import.model.step2')}
              </Typography>)}
            {!pv && !pq.error && <Typography sx={{ color: 'text.secondary' }}>{t('data.import.loading')}</Typography>}
            {pq.error && <Alert severity="error" sx={ERR_SX}>{errorText(pq.error, t('data.loadFailed'))}</Alert>}
            {b?.status === 'REJECTED' && <Alert severity="error" sx={ERR_SX}>{t('data.import.rejected')}</Alert>}
            {b?.status === 'VALIDATED' && b.error_count > 0 && (
              <Alert severity="error" sx={ERR_SX}>
                {t((fieldsOwed ? 'data.import.model.fixFields' : 'data.import.fixErrors')
                  + (b.error_count === 1 ? 'One' : ''), { n: b.error_count })}
              </Alert>)}
            {committable && b.insert_count + b.update_count + (b.retire_count ?? 0) === 0 && (
              <Alert severity="info" sx={ERR_SX}>{t('data.import.nothingToChange')}</Alert>)}
            {pv && <Preview key={b.import_batch_id} pv={pv} cfg={phaseCfg} />}
            {committable && (inEntities || b.insert_count > 0 || askUpdates || askRetires) && (
              <Card sx={{ mt: 2 }} bodySx={{ gap: 1.25 }}>
                <SectionLabel>{t('components.import.allOrNone')}</SectionLabel>
                {inEntities && (
                  <Alert severity="warning" sx={{ whiteSpace: 'pre-wrap' }}>{t('data.import.model.step1Confirm')}</Alert>)}
                {b.insert_count > 0 && (
                  <Box>
                    <Typography sx={{ fontSize: 13.5, mb: 1 }}>{t('data.import.confirmBody', { n: b.insert_count })}</Typography>
                    <TextField id="import-confirm-count" label={t('data.import.confirmLabel')} value={typed}
                      onChange={(e) => setTyped(e.target.value)} sx={{ width: 220 }}
                      error={typed.trim() !== '' && !insertsOk}
                      helperText={typed.trim() !== '' && !insertsOk ? t('data.import.confirmMismatch') : ' '}
                      slotProps={{ htmlInput: { inputMode: 'numeric', maxLength: 6 } }} />
                  </Box>
                )}
                {askUpdates && (
                  <Box>
                    <Typography sx={{ fontSize: 13.5, mb: 1 }}>{t(cfg.confirm.updates, { n: b.update_count })}</Typography>
                    <TextField id="import-confirm-updates" label={t(cfg.confirm.updatesLabel)} value={typedUpdates}
                      onChange={(e) => setTypedUpdates(e.target.value)} sx={{ width: 220 }}
                      error={typedUpdates.trim() !== '' && !updatesOk}
                      helperText={typedUpdates.trim() !== '' && !updatesOk ? t('data.import.flow.countMismatch') : ' '}
                      slotProps={{ htmlInput: { inputMode: 'numeric', maxLength: 6 } }} />
                  </Box>
                )}
                {askRetires && (
                  <Box>
                    <Typography sx={{ fontSize: 13.5, mb: 1 }}>{t(cfg.confirm.retires, { n: b.retire_count })}</Typography>
                    <TextField id="import-confirm-retires" label={t(cfg.confirm.retiresLabel)} value={typedRetires}
                      onChange={(e) => setTypedRetires(e.target.value)} sx={{ width: 220 }}
                      error={typedRetires.trim() !== '' && !retiresOk}
                      helperText={typedRetires.trim() !== '' && !retiresOk ? t('data.import.flow.countMismatch') : ' '}
                      slotProps={{ htmlInput: { inputMode: 'numeric', maxLength: 6 } }} />
                  </Box>
                )}
              </Card>
            )}
          </>
        )}

        {step === 'done' && done && (
          <Stack spacing={1.5}>
            {file && <FileInfo file={file} />}
            {entitiesDone && (
              <Alert severity="success">
                {t('data.import.model.entitiesSummary', { inserts: entitiesDone.insert_count,
                  updates: entitiesDone.update_count, matches: entitiesDone.match_count })}
              </Alert>)}
            <Alert severity="success">
              {t(isBook ? 'data.import.model.fieldsSummary' : cfg.committed ?? 'data.import.committed',
                { inserts: done.insert_count, updates: done.update_count, matches: done.match_count,
                  retires: done.retire_count ?? 0 })}
            </Alert>
            {cfg.reexport && (done.insert_count > 0 || (cfg.reexport !== true && done.update_count + (done.retire_count ?? 0) > 0)) && (
              <Alert severity="info">{t(cfg.reexport === true ? 'data.import.reexport' : cfg.reexport)}</Alert>)}
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        {step === 'target' && (
          <>
            <Button onClick={onClose}>{t('common.cancel')}</Button>
            <Button variant="contained" onClick={() => { say(); setStep('file'); }}>{t('data.import.next')}</Button>
          </>
        )}
        {step === 'file' && (
          <>
            {!entitiesDone && <Button onClick={() => { say(); setStep('target'); }} disabled={busy}>{t('data.import.back')}</Button>}
            {fieldsOwed
              ? <Button onClick={later} disabled={busy}>{t('data.import.model.later')}</Button>
              : <Button onClick={onClose} disabled={busy}>{t('common.cancel')}</Button>}
            <Button variant="contained" disabled={!file || busy}
              onClick={() => { say(); upload.mutate(); }}>{t(upload.isPending ? 'data.import.checking' : 'data.import.upload')}</Button>
          </>
        )}
        {step === 'review' && (
          <>
            {fieldsOwed
              ? <Button onClick={later} disabled={busy}>{t('data.import.model.later')}</Button>
              : <Button onClick={onClose} disabled={busy}>{t('common.cancel')}</Button>}
            <Button onClick={reupload} disabled={busy}>
              {t(fieldsOwed ? 'data.import.model.reuploadFields' : 'data.import.reupload')}
            </Button>
            {committable && (
              <Button variant="contained" color="warning" disabled={!countOk || busy}
                onClick={() => { say(); commit.mutate(); }}>
                {t(commit.isPending || fieldsStep.isPending ? 'data.import.committing'
                  : inEntities ? 'data.import.model.commitEntities' : 'data.import.commit')}
              </Button>)}
          </>
        )}
        {step === 'done' && <Button variant="contained" onClick={onClose}>{t('data.import.close')}</Button>}
      </DialogActions>
      {leaveTo != null && fieldsOwed && (
        <Dialog open onClose={() => setLeaveTo(null)} maxWidth="xs">
          <DialogTitle>{t('data.import.model.leaveTitle')}</DialogTitle>
          <DialogContent><Typography>{t('data.import.model.leaveBody')}</Typography></DialogContent>
          <DialogActions>
            <Button onClick={() => { later(); navigate(leaveTo); }} disabled={busy}>
              {t('data.import.model.later')}
            </Button>
            <Button variant="contained" onClick={() => setLeaveTo(null)}>{t('data.import.model.stay')}</Button>
          </DialogActions>
        </Dialog>)}
    </Dialog>
  );
}


/** The Export and Import buttons of a one-target list page (slice 1e-a: the FR and Issue lists). Export is open to
 * every viewer; Import only to an editor (useCanEdit — presentation only, the guards still refuse). */
export function ListImportActions({ projectId, target, canEdit, onNotice, onError,
  exportLabel = 'data.import.exportList', importLabel = 'data.import.importList' }) {
  const [open, setOpen] = useState(false);
  const exp = useMutation({
    mutationFn: () => importApi.export(projectId, target),
    onSuccess: (name) => onNotice(t('data.import.exported', { name })),
    onError: (err) => onError(errorText(err, t('data.import.downloadFailed'))),
  });
  return (
    <>
      <Button startIcon={<DownloadRounded />} disabled={exp.isPending}
        onClick={() => { onError(''); exp.mutate(); }}>{t(exportLabel)}</Button>
      {canEdit && (
        <Button variant="outlined" startIcon={<UploadFileRounded />} onClick={() => setOpen(true)}>
          {t(importLabel)}</Button>)}
      {open && <ImportWizard projectId={projectId} targets={[target]} initialTarget={target} onClose={() => setOpen(false)} />}
    </>
  );
}
