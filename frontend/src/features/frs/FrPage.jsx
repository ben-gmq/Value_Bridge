import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Snackbar, TextField } from '@mui/material';
import { errorText, isStale } from '../../api/client';
import { appApi, frApi } from '../../api/scope';
import { useLeaveGuard } from '../../app/leaveGuard';
import { keys } from '../../app/links';
import { refreshScope } from '../../app/refreshScope';
import { useCanEdit } from '../../app/useCanEdit';
import { isHidden } from '../../app/launchScope';
import { useCodes } from '../../app/useCodes';
import { useComponents } from '../../app/useComponents';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { ConflictDialog } from '../../components/ConflictDialog';
import { Card, SectionLabel, Segmented, Tag } from '../../components/kit';
import { LeaveDialog } from '../../components/LeaveDialog';
import { Page } from '../../components/Page';
import { t } from '../../i18n/t';
import { SimpleSelect, blankToNull, useEditForm, useFormSave } from '../processes/chartKit';
import { CodeTitle, FrWarnings, INTERFACE, SaveState, TwoCol, systemOptions, warningList } from './frKit';
import { FrBrsCard } from './FrBrsCard';
import { FrTraceCard } from './FrTraceCard';
import { InterfaceCard } from './InterfaceCard';
import { FrEffort, FrEffortSide } from '../effort/FrEffort';

const pickFr = (f) => ({ fr_name: f.fr_name ?? '', fr_type_code: f.fr_type_code,
  fulfilment_status_code: f.fulfilment_status_code, application_id: f.application_id ?? '',
  description: f.description ?? '', acceptance_note: f.acceptance_note ?? '' });
const CODES = new Set(['fr_type_code', 'fulfilment_status_code']);

export default function FrPage() {
  const { projectId, frId } = useParams();
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const q = useQuery({ queryKey: keys.fr(frId), queryFn: () => frApi.get(frId) });
  const fr = q.data;
  const { isOn } = useComponents(projectId);
  const appsQ = useQuery({ queryKey: keys.applications(projectId), queryFn: () => appApi.list(projectId) });
  const { codes: types, options: typeOptions, getLabel: typeLabel } = useCodes(projectId, 'FR_TYPE');
  const { options: statusOptions, getLabel: statusLabel } = useCodes(projectId, 'FR_FULFILMENT_STATUS');
  const form = useEditForm(fr, pickFr);
  const [notice, setNotice] = useState('');
  const [warnings, setWarnings] = useState([]);
  const [effortChange, setEffortChange] = useState(null);     // DR6c-P2: a type change re-priced the FR
  const [actionError, setActionError] = useState('');
  const [confirmRetire, setConfirmRetire] = useState(false);
  const [leave, setLeave] = useLeaveGuard(() => (form.dirty ? { count: form.changed.length, name: fr.fr_number } : null));

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: keys.fr(frId) });
    qc.invalidateQueries({ queryKey: keys.frs(projectId) });
    qc.invalidateQueries({ queryKey: keys.frTrace() });
    qc.invalidateQueries({ queryKey: keys.appLinks() });                 // the systems' pages and counts
    qc.invalidateQueries({ queryKey: keys.applications(projectId) });
    refreshScope(qc, projectId);
  };
  const save = useFormSave({
    save: () => {
      // Only what the user changed: an untouched field never reverts someone else's edit.
      const body = { row_version: form.version };
      for (const k of form.changed) {
        if (k === 'application_id') body.application_id = form.values.application_id === '' ? null : form.values.application_id;
        else body[k] = CODES.has(k) ? form.values[k] : blankToNull(form.values[k]);
      }
      if ('fr_name' in body) body.fr_name = form.values.fr_name.trim();
      return frApi.update(fr.fr_id, body);
    },
    onSaved: (row) => { form.saved(row); qc.setQueryData(keys.fr(frId), row); refreshAll();
      setWarnings(warningList(row.warnings).filter((w) => w.code !== 'effort_changed')); setEffortChange(row.effort_change ?? null);
      setNotice(t('frs.saved')); },
  });
  const reload = async () => {
    try {
      const fresh = await qc.fetchQuery({ queryKey: keys.fr(frId), queryFn: () => frApi.get(frId) });
      form.rebase(fresh);
      save.setError('');
    } catch (err) {
      save.setError(errorText(err, t('common.error')));
    } finally {
      save.setConflict(false);
    }
  };
  // A retire refused while BRs still link the FR (Q-13, S10b-2) shows the server's detail, which names them.
  const actionFail = (err) => {
    refreshAll();
    setActionError(isStale(err) ? t('frs.staleAction') : errorText(err, t('common.saveFailed')));
  };
  const retire = useMutation({
    mutationFn: () => frApi.retire(fr.fr_id, fr.row_version),
    onSuccess: () => { setConfirmRetire(false); setActionError(''); refreshAll(); setNotice(t('frs.retired')); },
    onError: (err) => { setConfirmRetire(false); actionFail(err); },
  });
  const restore = useMutation({
    mutationFn: () => frApi.restore(fr.fr_id),
    onSuccess: (row) => { setActionError(''); qc.setQueryData(keys.fr(frId), row); refreshAll();
      setNotice(t('frs.restored', { number: row.fr_number })); },
    onError: actionFail,
  });

  if (q.error) return <Page title={t('frs.back')} error={errorText(q.error)} />;
  if (!fr || !form.values) return <Page title={t('frs.loading')} />;

  const v = form.values;
  const live = fr.is_active;
  const editable = live && canEdit;
  const busy = save.m.isPending || retire.isPending || restore.isPending;
  const system = (appsQ.data ?? []).find((a) => a.application_id === fr.application_id);
  const sysOpts = systemOptions(appsQ.data, fr.application_id ? { ...system, application_id: fr.application_id } : null);
  // UF-3: an interface has a source and a target instead. The picker stays while a system is set, so it can be cleared.
  const becomes = types.find((c) => c.code === v.fr_type_code)?.behaviour_code ?? fr.fr_type_behaviour;
  const showSystem = v.application_id !== '' || (becomes !== INTERFACE && isOn('APPLICATION')) || form.changed.includes('application_id');
  const labels = { fr_name: t('frs.name'), fr_type_code: t('frs.type'), fulfilment_status_code: t('frs.status'),
    application_id: t('frs.system'), description: t('frs.description'), acceptance_note: t('frs.acceptanceNote') };
  const shown = (k) => (k === 'fr_type_code' ? typeLabel(v[k]) : k === 'fulfilment_status_code' ? statusLabel(v[k])
    : k === 'application_id' ? (sysOpts.find((o) => o.value === v[k])?.label ?? t('frs.noSystem')) : v[k]);
  const unsaved = Object.fromEntries(form.changed.map((k) => [labels[k], shown(k)]));
  const text = (name, rows = 2, max = 4000) => (
    <TextField fullWidth multiline={rows > 1} minRows={rows > 1 ? rows : undefined} id={`fr-${name}`}
      label={labels[name]} disabled={!editable} value={v[name]} required={name === 'fr_name'}
      onChange={(e) => form.set(name, e.target.value)} slotProps={{ htmlInput: { maxLength: max } }} />
  );
  const select = (name, options, extra = {}) => (editable ? (
    <SimpleSelect id={`fr-${name}`} label={labels[name]} value={v[name]} onChange={(c) => form.set(name, c)}
      options={options} {...extra} />
  ) : <TextField fullWidth size="small" disabled label={labels[name]} value={shown(name)} />);

  const actions = (
    <>
      {canEdit && (live ? (
        <Button variant="outlined" color="warning" disabled={busy} onClick={() => { setActionError(''); setConfirmRetire(true); }}>{t('frs.retire')}</Button>
      ) : (
        <Button variant="outlined" disabled={busy} onClick={() => { setActionError(''); restore.mutate(); }}>{t('frs.restore')}</Button>
      ))}
      {editable && (
        <>
          <Button variant="outlined" disabled={!form.dirty || busy} onClick={form.discard}>{t('frs.discard')}</Button>
          <Button variant="contained" disabled={!form.dirty || busy || !v.fr_name.trim()}
            onClick={() => { save.setError(''); save.m.mutate(); }}>{t('frs.save')}</Button>
        </>)}
    </>
  );

  const main = (
    <>
      <FrBrsCard projectId={projectId} fr={fr} editable={editable} onChanged={refreshAll} onWarnings={setWarnings} onNotice={setNotice} />
      <Card title={t('frs.cardTitle')} action={<SaveState version={form.version} dirty={form.dirty} retired={!live} />}>
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'repeat(2, minmax(0,1fr))' } }}>
          {showSystem && select('application_id', sysOpts, { allowEmpty: true, emptyLabel: t('frs.noSystem') })}
          {select('fulfilment_status_code', statusOptions(fr.fulfilment_status_code).map((c) => ({ value: c.code, label: c.label })))}
          <Box sx={{ gridColumn: '1 / -1' }}>{text('fr_name', 1, 200)}</Box>
        </Box>
        <Box sx={{ display: 'flex', gap: 3, flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
            <SectionLabel>{labels.fr_type_code}</SectionLabel>
            {editable ? (
              <Segmented label={labels.fr_type_code} value={v.fr_type_code} onChange={(c) => form.set('fr_type_code', c)}
                options={typeOptions(fr.fr_type_code).map((c) => ({ value: c.code, label: c.label }))} />
            ) : <Box><Tag tone="navy">{typeLabel(v.fr_type_code)}</Tag></Box>}
          </Box>
          {!isHidden('EFFORT') && <FrEffort key={`${fr.row_version}-${fr.complexity_code}`} projectId={projectId} fr={fr}
            onRated={(row) => { qc.setQueryData(keys.fr(frId), row); form.rebase(row); refreshAll();   // keeps typed edits (sara M-1)
              setNotice(row.effort_days != null ? t('effort.fr.rated', { days: row.effort_days }) : t('frs.saved')); }} />}
        </Box>
        {text('description', 3)}
        {text('acceptance_note', 3)}
      </Card>
      {/* D-27: only an FR whose type behaves as an interface carries interface detail (never a code test) */}
      {fr.fr_type_behaviour === INTERFACE && <InterfaceCard projectId={projectId} fr={fr} onNotice={setNotice} />}
    </>
  );

  const side = (
    <>
      {!isHidden('EFFORT') && <FrEffortSide projectId={projectId} fr={fr} />}
      <FrTraceCard projectId={projectId} fr={fr} system={system} />
    </>
  );

  return (
    <Page title={<CodeTitle code={fr.fr_number} name={fr.fr_name} />} subtitle={t(fr.fr_type_behaviour === INTERFACE ? 'frs.detailSubtitleInterface' : 'frs.detailSubtitle')}
      crumb={fr.fr_number} actions={actions}>
      {actionError && <Alert severity="error" sx={{ mb: 2, whiteSpace: 'pre-wrap' }} onClose={() => setActionError('')}>{actionError}</Alert>}
      {save.error && <Alert severity="error" sx={{ mb: 2, whiteSpace: 'pre-wrap' }}>{save.error}</Alert>}
      <FrWarnings warnings={warnings} onClose={() => setWarnings([])} />
      {!isHidden('EFFORT') && effortChange && (
        <Alert severity="warning" sx={{ mb: 2 }} onClose={() => setEffortChange(null)}>
          {t('effort.fr.changed', { from: effortChange.previous_days ?? t('effort.fr.notRated'), to: effortChange.new_days })}</Alert>)}
      <TwoCol main={main} side={side} />

      <ConflictDialog open={save.conflict} unsaved={unsaved} onReload={reload} onClose={() => save.setConflict(false)} />
      <ConfirmDialog open={confirmRetire} title={t('frs.retireTitle')}
        body={t('frs.retireBody', { number: fr.fr_number })} confirmLabel={t('frs.retire')}
        busy={retire.isPending} onClose={() => setConfirmRetire(false)} onConfirm={() => retire.mutate()} />
      <LeaveDialog pending={leave} saving={save.m.isPending} onStay={() => setLeave(null)}
        onDiscard={() => { const go = leave.go; form.discard(); setLeave(null); go(); }}
        onSave={() => { const go = leave.go; save.setError('');       // a refusal keeps the page, the edits and its message
          save.m.mutate(undefined, { onSuccess: go, onSettled: () => setLeave(null) }); }} />
      <Snackbar open={Boolean(notice)} autoHideDuration={3000} onClose={() => setNotice('')} message={notice} />
    </Page>
  );
}
