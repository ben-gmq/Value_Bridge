import { useMemo, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Alert, Autocomplete, Box, Button, IconButton, Link, Table, TableBody, TableCell, TableHead, TableRow, TextField,
  Tooltip, Typography } from '@mui/material';
import CloseRounded from '@mui/icons-material/CloseRounded';
import { errorText, isStale } from '../../api/client';
import { bfcApi, brApi, frApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { Card, Code, Tag } from '../../components/kit';
import { t } from '../../i18n/t';
import { warningList } from './frKit';

const byCode = (a, b) => a.hier_code.localeCompare(b.hier_code, undefined, { numeric: true });

/**
 * UF-1: an FR starts with the business requirements it serves (D-52) — function, process and BR number, several at a
 * time. Each link is the same row the BR's own panel writes, on the BR's route; it saves at once, apart from the form.
 */
export function FrBrsCard({ projectId, fr, editable, onChanged, onWarnings, onNotice }) {
  const [picked, setPicked] = useState([]);
  const [error, setError] = useState('');
  const [removing, setRemoving] = useState(null);
  const linksQ = useQuery({ queryKey: keys.frBrs(fr.fr_id), queryFn: () => frApi.brs(fr.fr_id) });
  const brsQ = useQuery({ queryKey: [...keys.brs(projectId), { retired: false }], queryFn: () => brApi.list(projectId) });
  const treeQ = useQuery({ queryKey: [...keys.tree(projectId), { retired: false, set: 'TO_BE' }],
    queryFn: () => bfcApi.tree(projectId, false, 'TO_BE') });
  // BR id → its process and the function that process sits in
  const places = useMemo(() => {
    const nodes = new Map((treeQ.data ?? []).map((n) => [n.bfc_node_id, n]));
    return new Map((brsQ.data ?? []).map((b) => {
      const process = nodes.get(b.bfc_node_id);
      return [b.br_id, { process, fn: process && nodes.get(process.parent_bfc_node_id) }];
    }));
  }, [treeQ.data, brsQ.data]);
  const rows = useMemo(() => [...(linksQ.data ?? [])].sort(byCode), [linksQ.data]);
  const options = useMemo(() => {
    const taken = new Set(rows.map((r) => r.br_id));
    return (brsQ.data ?? []).filter((b) => b.is_active && !taken.has(b.br_id) && places.get(b.br_id)?.process)
      .map((b) => { const { process, fn } = places.get(b.br_id);
        return { br_id: b.br_id, br_number: b.br_number, hier_code: process.hier_code, node_name: process.node_name,
          fn: fn ? `${fn.hier_code} ${fn.node_name}` : '' }; })
      .sort(byCode);
  }, [brsQ.data, places, rows]);

  // One link per BR, in turn: a refusal names its BR and stays picked, the others are kept.
  const add = useMutation({
    mutationFn: async (list) => {
      const failed = [];
      const warnings = [];
      for (const o of list) {
        try {
          const row = await frApi.linkToBr(o.br_id, { fr_id: fr.fr_id, coverage_note: null });
          warnings.push(...(row.warnings ?? []));
        } catch (err) { failed.push({ o, text: `${o.br_number}: ${errorText(err, t('common.saveFailed'))}` }); }
      }
      return { failed, warnings, added: list.length - failed.length };
    },
    onSuccess: ({ failed, warnings, added }) => {
      setPicked(failed.map((f) => f.o));
      setError(failed.map((f) => f.text).join('\n'));
      onWarnings(warningList(warnings));
      onChanged();
      if (added) onNotice(t('frs.brLinks.added', { n: added }));
    },
  });
  const remove = useMutation({
    mutationFn: (r) => frApi.unlinkFromBr(r.br_id, r.br_function_requirement_id, r.row_version),
    onSuccess: (res, r) => { setError(''); onWarnings(warningList(res?.warnings)); onChanged();
      onNotice(t('frs.brLinks.removed', { br: r.br_number })); },
    onSettled: () => setRemoving(null),
    onError: (err) => { onChanged(); setError(isStale(err) ? t('frs.staleAction') : errorText(err, t('common.saveFailed'))); },
  });
  const busy = add.isPending || remove.isPending;
  const loadError = linksQ.error || brsQ.error || treeQ.error;

  return (
    <Card title={t('frs.brLinks.title')} action={linksQ.data && (rows.length
      ? <Tag tone="purple">{t('frs.trace.brLinkCount', { n: rows.length })}</Tag> : <Tag tone="caution">{t('frs.untracedChip')}</Tag>)}>
      {loadError && <Alert severity="error">{errorText(loadError)}</Alert>}
      {error && <Alert severity="error" sx={{ whiteSpace: 'pre-wrap' }} onClose={() => setError('')}>{error}</Alert>}
      {linksQ.isLoading && <Typography sx={{ color: 'text.secondary' }}>{t('frs.loading')}</Typography>}
      {linksQ.data && rows.length === 0 && (
        <Typography sx={{ fontSize: 14, color: 'text.secondary' }}>{t(editable ? 'frs.brLinks.noneAdd' : 'frs.brLinks.none')}</Typography>)}
      {rows.length > 0 && (
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small" aria-label={t('frs.brLinks.title')}
            sx={(th) => ({ '& th': { fontSize: 12.5, fontWeight: 600, color: th.vars.palette.brand.muted }, '& td': { fontSize: 14 },
              '& tr > :first-of-type': { pl: 0 }, '& tr > :last-of-type': { pr: 0 } })}>
            <TableHead><TableRow>
              <TableCell>{t('frs.brLinks.function')}</TableCell>
              <TableCell>{t('frs.brLinks.process')}</TableCell>
              <TableCell>{t('frs.trace.br')}</TableCell>
              {editable && <TableCell />}
            </TableRow></TableHead>
            <TableBody>
              {rows.map((r) => {
                const fn = places.get(r.br_id)?.fn;
                return (
                  <TableRow key={r.br_function_requirement_id}>
                    <TableCell sx={{ color: 'text.secondary' }}>{fn ? <><Code tone="muted" sx={{ fontSize: 12.5, mr: 0.75 }}>{fn.hier_code}</Code>{fn.node_name}</> : '—'}</TableCell>
                    <TableCell><Code tone="muted" sx={{ fontSize: 12.5, mr: 0.75 }}>{r.hier_code}</Code>{r.node_name}</TableCell>
                    <TableCell>
                      <Link component={RouterLink} to={links.requirement(projectId, r.br_id)} underline="hover"><Code tone="purple">{r.br_number}</Code></Link>
                    </TableCell>
                    {editable && (
                      <TableCell align="right">
                        <Tooltip title={t('frs.brLinks.remove', { br: r.br_number })}>
                          <span>
                            <IconButton size="small" disabled={busy} aria-label={t('frs.brLinks.remove', { br: r.br_number })}
                              onClick={() => setRemoving(r)}><CloseRounded fontSize="small" /></IconButton>
                          </span>
                        </Tooltip>
                      </TableCell>)}
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </Box>)}
      {editable && (
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', flexWrap: 'wrap' }}>
          <Autocomplete multiple disableCloseOnSelect size="small" id="fr-add-brs" options={options} value={picked} disabled={busy}
            loading={brsQ.isLoading || treeQ.isLoading} onChange={(_, v) => setPicked(v)} sx={{ flex: '1 1 320px', minWidth: 0 }}
            groupBy={(o) => o.fn} getOptionKey={(o) => o.br_id} isOptionEqualToValue={(a, b) => a.br_id === b.br_id}
            getOptionLabel={(o) => `${o.br_number} · ${o.hier_code} ${o.node_name}`}
            noOptionsText={t('frs.brLinks.noOptions')}
            renderInput={(p) => <TextField {...p} label={t('frs.brLinks.pick')} />} />
          <Button variant="outlined" disabled={busy || picked.length === 0} onClick={() => { setError(''); add.mutate(picked); }}>
            {t('frs.brLinks.add')}</Button>
        </Box>)}
      <ConfirmDialog open={Boolean(removing)} title={t('frs.brLinks.removeTitle')} confirmLabel={t('frs.brLinks.removeConfirm')}
        body={removing ? t('frs.brLinks.removeBody', { br: `${removing.br_number} ${removing.node_name}`, fr: fr.fr_number }) : ''}
        busy={remove.isPending} onClose={() => setRemoving(null)} onConfirm={() => remove.mutate(removing)}>
        {removing?.coverage_note && <Alert severity="warning" sx={{ whiteSpace: 'pre-wrap' }}>
          {t('frs.brLinks.removeNote', { note: removing.coverage_note })}</Alert>}
      </ConfirmDialog>
    </Card>
  );
}
