import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Link as RouterLink, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Handle, Position, useNodesInitialized, useNodesState, useReactFlow, useStore, useStoreApi } from '@xyflow/react';
import { Alert, Box, Button, ButtonBase, Divider, FormControlLabel, IconButton, Switch, Table, TableBody, TableCell, TableHead, TableRow,
  Tooltip, Typography } from '@mui/material';
import { useTheme } from '@mui/material/styles';
import BoltRounded from '@mui/icons-material/BoltRounded';
import ChevronRightRounded from '@mui/icons-material/ChevronRightRounded';
import CloseRounded from '@mui/icons-material/CloseRounded';
import ScheduleRounded from '@mui/icons-material/ScheduleRounded';
import { errorText } from '../../api/client';
import { dfdApi, layoutApi } from '../../api/scope';
import { keys, links } from '../../app/links';
import { useCanEdit } from '../../app/useCanEdit';
import { useComponents } from '../../app/useComponents';
import { CanvasHeader, DiagramGrid, LegendSwatch, NodeFlag, nodeFrame, nodeHeader, toneColors } from '../../canvas/CanvasChrome';
import { edgeLook } from '../../canvas/edges';
import { ModelCanvas } from '../../canvas/ModelCanvas';
import { LOW_ZOOM } from '../../canvas/layout';
import { useLayoutSave } from '../../canvas/useLayoutSave';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { CopyMermaidButton } from '../../components/CopyMermaidButton';
import { Card, Code, ListRow, SectionLabel, Segmented, Status, Tag } from '../../components/kit';
import { Page } from '../../components/Page';
import { t } from '../../i18n/t';
import { DrawNotice, useDfdDraw } from './DfdDraw';
import { DfdEdge } from './DfdEdge';
import { LABEL_W, MARK, TRIG, buildLayout, drawnStores, farNode, flowId, markClear, partyNode, splitParts, stepNode, storeNode,
  styleEdges, systemCodes, trigNode } from './dfdLayout';
import { FlowFileButton } from './FlowFileDialog';
import { isHidden } from '../../app/launchScope';

// The DFD of one parent node — the one process diagram (D-38, D-46, D-47, D-49; slice7_schema §9.8).
// Lanes are performers; a process sits in its lane at the column of its derived rank (order comes from the data: B
// follows A when B reads what A writes). What starts or feeds a process stands above it, what it makes below it, all
// inside its lane (HR-4; dfdLayout.js). An editor may draw a connection (D-65, slice 13d — DfdDraw.jsx), which writes
// the same row the step panel writes; every other fact of a step is edited on the step.
// D-51: laid out as mockup 02 — the canvas card with counts and legend, and an inspector at the right.
// Open at a zoom where box text reads as in mockup 02: a diagram too wide for that opens at its left edge
// and pans, rather than shrinking to fit.
const READABLE = 0.75;

const EDGE_ROOM = 12;

/** Inside the canvas: once the boxes are measured, fit the diagram — or, where fitting would shrink it below
 * READABLE, show it at READABLE from its top-left corner, or from the selected box if that would be out of sight. Runs
 * per diagram and part, never after a drag. It sets the view itself, a frame later than React Flow's own first fit,
 * which would otherwise win. */
function ReadableFit({ scope, selRef }) {
  const rf = useReactFlow();
  const store = useStoreApi();
  const ready = useNodesInitialized();
  useEffect(() => {
    if (!ready) return undefined;
    const frame = requestAnimationFrame(() => {
      const { width, height } = store.getState();
      const all = rf.getNodesBounds(rf.getNodes());      // lanes included: their names (who performs) stay in view
      const fit = Math.min((width - EDGE_ROOM * 2) / all.width, (height - EDGE_ROOM * 2) / all.height, 1);
      const zoom = Math.max(fit, READABLE);
      const start = (room, from, size) => Math.max(EDGE_ROOM, (room - size * zoom) / 2) - from * zoom;
      const view = { x: start(width, all.x, all.width), y: start(height, all.y, all.height), zoom };
      const box = selRef.current && rf.getNode(selRef.current);
      if (box && (box.position.y + box.data.size.h) * zoom + view.y > height) {
        view.y = height / 2 - (box.position.y + box.data.size.h / 2) * zoom;
      }
      rf.setViewport(view);
    });
    return () => cancelAnimationFrame(frame);
  }, [ready, scope, rf, store, selRef]);
  return null;
}
const DIAGRAM = 'DFD';

const useLowZoom = () => useStore((s) => s.transform[2] < LOW_ZOOM);

// Connectors show only while the user may draw (D-65): an editor, on a chart whose DFD is on. Otherwise
// they stay mounted, hidden, so edges attach. A trigger only starts a line (it starts a step); a condition's boxes (`fixed`)
// take none: it is written on the process.
const HIDDEN = { opacity: 0, pointerEvents: 'none' };
const DrawContext = createContext(false);
function Ends({ startOnly = false, fixed = false }) {
  const draw = useContext(DrawContext);
  const inOk = draw && !startOnly && !fixed;
  const outOk = draw && !fixed;
  return (
    <>
      <Handle type="target" position={Position.Left} id="t-L" isConnectable={inOk} style={inOk ? undefined : HIDDEN} />
      <Handle type="source" position={Position.Right} id="s-R" isConnectable={outOk} style={outOk ? undefined : HIDDEN} />
    </>
  );
}

// Going to another part of a long diagram (HR-6): the page's own function (part, box to select there).
const PartContext = createContext(() => {});

/** The letter a connector and the box it stands for share. */
function LinkLetter({ children, tone }) {
  return (
    <Box component="span" sx={(th) => ({ minWidth: 20, height: 20, px: 0.5, borderRadius: '10px', flexShrink: 0, display: 'inline-flex',
      alignItems: 'center', justifyContent: 'center', fontSize: 11.5, fontWeight: 700, border: `1.5px solid ${toneColors(th, tone)[0]}`,
      color: th.vars.palette.text.primary })}>{children}</Box>
  );
}

const chipSx = (th) => ({ height: 20, pl: 0.75, borderRadius: '10px', fontSize: 11.5, fontWeight: 600, color: th.vars.palette.brand.link,
  bgcolor: th.vars.palette.brand.navyTint, whiteSpace: 'nowrap', '&:hover, &:focus-visible': { textDecoration: 'underline' } });

function PartChip({ part, node, name }) {
  const goTo = useContext(PartContext);
  return (
    <ButtonBase className="nodrag" aria-label={t('processes.dfdGoToPart', { n: part + 1, name })} onClick={(e) => { e.stopPropagation(); goTo(part, node); }}
      sx={chipSx}>
      {t('processes.dfdPart', { n: part + 1 })}<ChevronRightRounded sx={{ fontSize: 15 }} />
    </ButtonBase>
  );
}

/** In a box other parts use: its letter and the parts that show a connector to it. */
function LinkRow({ id, link, name, tone }) {
  if (!link) return null;
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', columnGap: 0.5, rowGap: '6px', mt: '6px' }}>
      <LinkLetter tone={tone}>{link.letter}</LinkLetter>
      {link.others.map((p) => <PartChip key={p} part={p} node={id} name={name} />)}
    </Box>
  );
}

const KIND_TONE = { store: 'teal', party: 'navy', trigger: 'navy' };

/** A connector: the store, party or trigger of another part, by its letter and name. A line to it is a line to that box. */
function ConnectorBox({ id, data, selected }) {
  const low = useLowZoom();
  const tone = KIND_TONE[data.kind];
  return (
    <Box aria-label={t('processes.dfdConnector')} sx={(th) => ({ ...nodeFrame(th, tone, { selected, dashed: true, radius: 14 }),
      width: data.size.w, minHeight: data.size.h, px: 1.25, py: 0.75 })}>
      <Ends startOnly={data.kind === 'trigger'} />
      <Box sx={{ visibility: low ? 'hidden' : 'visible' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mb: 0.5 }}>
          <LinkLetter tone={tone}>{data.link.letter}</LinkLetter>
          <Code tone={data.code ? tone : 'muted'} sx={{ fontSize: 11.5, flexGrow: 1 }}>{data.code ?? t('processes.dfdTrigger')}</Code>
          <PartChip part={data.link.home} node={id} name={data.name} />
        </Box>
        <Typography sx={{ fontSize: 13.5, fontWeight: 600, lineHeight: '17px', overflowWrap: 'anywhere' }}>{data.name}</Typography>
      </Box>
    </Box>
  );
}

/** The question a process ends with (CS-1): the whole question, and the diamond its cases leave from. */
function DecisionBox({ data, selected }) {
  const low = useLowZoom();
  return (
    <Box aria-label={t('processes.dfdDecision')} sx={{ position: 'relative', width: data.size.w, minHeight: data.size.h, display: 'flex',
      alignItems: 'flex-start', gap: 1 }}>
      <Ends fixed />
      <Typography sx={{ flex: '1 1 0', minWidth: 0, minHeight: MARK, display: 'flex', alignItems: 'center', justifyContent: 'flex-end', textAlign: 'right',
        fontSize: 13.5, fontWeight: 600, lineHeight: '17px', overflowWrap: 'anywhere', visibility: low ? 'hidden' : 'visible' }}>{data.question}</Typography>
      <Box aria-hidden sx={{ width: MARK, height: MARK, flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Box sx={(th) => ({ width: MARK / Math.SQRT2, height: MARK / Math.SQRT2, transform: 'rotate(45deg)', borderRadius: '3px',
          border: `2px solid ${selected ? th.vars.palette.brand.ftcViolet : th.vars.palette.brand.level4}`, bgcolor: th.vars.palette.background.paper,
          backgroundImage: `linear-gradient(${th.vars.palette.brand.purpleTint}, ${th.vars.palette.brand.purpleTint})`, display: 'flex',
          alignItems: 'center', justifyContent: 'center' })}>
          <Box component="span" sx={(th) => ({ transform: 'rotate(-45deg)', fontSize: 16, fontWeight: 700, color: th.vars.palette.brand.purpleText })}>?</Box>
        </Box>
      </Box>
    </Box>
  );
}

/** Where a case leaves this drawing or comes into it: "Ends here", or the process of another part or diagram, by name. */
function CaseEndBox({ data }) {
  const low = useLowZoom();
  const { projectId } = useParams();
  const { to, part } = data;
  if (!to) {
    return (
      <Box sx={{ position: 'relative', width: data.size.w, height: data.size.h, display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 1 }}>
        <Ends fixed />
        <Typography sx={{ fontSize: 13.5, fontWeight: 600, visibility: low ? 'hidden' : 'visible' }}>{t('processes.after.endsHere')}</Typography>
        <Box aria-hidden sx={(th) => ({ width: 26, height: 26, mr: `${(MARK - 26) / 2}px`, borderRadius: '50%', border: `2px solid ${th.vars.palette.brand.level4}`,
          bgcolor: th.vars.palette.background.paper, display: 'flex', alignItems: 'center', justifyContent: 'center',
          '&::after': { content: '""', width: 14, height: 14, borderRadius: '50%', bgcolor: th.vars.palette.brand.level4 } })} />
      </Box>
    );
  }
  return (
    <Box aria-label={t(data.arriving ? 'processes.dfdComesFrom' : 'processes.dfdLeadsTo')} sx={(th) => ({ ...nodeFrame(th, 'purple', { dashed: true, radius: 14 }),
      width: data.size.w, minHeight: data.size.h, px: 1.25, py: 0.75 })}>
      <Ends fixed />
      <Box sx={{ visibility: low ? 'hidden' : 'visible' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mb: 0.5 }}>
          <Code tone="purple" sx={{ fontSize: 11.5, flexGrow: 1 }}>{to.hier_code}</Code>
          {part != null ? <PartChip part={part} node={stepNode(to.bfc_node_id)} name={to.node_name} /> : (
            <ButtonBase className="nodrag" component={RouterLink} to={links.node(projectId, to.bfc_node_id, to.bfc_set_code)}
              aria-label={t('processes.dfdOpenOther', { name: to.node_name })} onClick={(e) => e.stopPropagation()} sx={chipSx}>
              {t('processes.dfdOtherDiagram')}<ChevronRightRounded sx={{ fontSize: 15 }} /></ButtonBase>)}
        </Box>
        <Typography sx={{ fontSize: 13.5, fontWeight: 600, lineHeight: '17px', overflowWrap: 'anywhere' }}>{to.node_name}</Typography>
      </Box>
    </Box>
  );
}

/** A step's gaps (the rule elements it misses), as the one short text its header shows. */
const gapText = (kinds) => (!kinds?.length ? null : kinds.length > 1 ? t('processes.dfdGap') : t(`processes.gap.${kinds[0]}`));

// Text is hidden with `visibility`, never `display: none`, so handle positions stay valid (§14.6).
function StepBox({ data, selected }) {
  const low = useLowZoom();
  const gap = gapText(data.gap);
  return (
    <Box sx={(th) => ({ ...nodeFrame(th, 'purple', { selected, warn: Boolean(data.gap) }), width: data.size.w, minHeight: data.size.h,
      display: 'flex', flexDirection: 'column' })}>
      <Ends />
      <Box sx={(th) => ({ ...nodeHeader(th, 'purple', { selected }), height: 26, flexShrink: 0, px: 1.25, display: 'flex',
        alignItems: 'center', justifyContent: 'space-between', gap: 1, visibility: low ? 'hidden' : 'visible' })}>
        <Code tone="purple" sx={{ fontSize: 12, fontWeight: 600 }}>{data.node.hier_code}</Code>
        {gap ? (
          <Tooltip title={t('processes.dfdGapHelp')}>
            <Typography noWrap sx={(th) => ({ fontSize: 11, fontWeight: 700, color: th.vars.palette.warning.main })}>{gap}</Typography>
          </Tooltip>
        ) : data.node.br_number && <Code tone="muted" sx={{ fontSize: 11.5 }}>{data.node.br_number}</Code>}
      </Box>
      <Box sx={{ px: 1.25, py: 0.75, visibility: low ? 'hidden' : 'visible' }}>
        <Typography sx={{ fontSize: 15, fontWeight: 700, lineHeight: 1.25, overflowWrap: 'anywhere' }}>{data.node.node_name}</Typography>
        {data.node.systems.length > 0 && (
          <Typography sx={(th) => ({ fontSize: 11.5, lineHeight: 1.35, color: th.vars.palette.brand.muted })}>{systemCodes(data.node)}</Typography>)}
      </Box>
    </Box>
  );
}

/** A trigger: the start circle (a clock and a double ring for a time) and its whole name beside it. */
function TriggerDot({ id, data, selected }) {
  const low = useLowZoom();
  const time = data.trigger.trigger_kind === 'TIME';
  const Icon = time ? ScheduleRounded : BoltRounded;
  const box = (
    <Box aria-label={t('processes.dfdTrigger')} sx={{ position: 'relative', width: data.size.w, minHeight: data.size.h, display: 'flex',
      alignItems: 'flex-end', gap: 1 }}>
      <Ends startOnly />
      <Box sx={(th) => ({ width: TRIG, height: TRIG, flexShrink: 0, borderRadius: '50%', border: time ? 4 : 2,
        borderStyle: time ? 'double' : 'solid', borderColor: selected ? th.vars.palette.brand.ftcViolet : th.vars.palette.text.secondary,
        boxShadow: selected ? `0 0 0 4px ${th.vars.palette.brand.purpleTint}` : 'none', bgcolor: th.vars.palette.background.paper,
        color: th.vars.palette.text.secondary, display: 'flex', alignItems: 'center', justifyContent: 'center' })}>
        <Icon sx={{ fontSize: 20 }} />
      </Box>
      <Box sx={{ minWidth: 0, alignSelf: 'center', visibility: low ? 'hidden' : 'visible' }}>
        <Typography sx={{ fontSize: 14.5, fontWeight: 700, lineHeight: 1.3, overflowWrap: 'anywhere' }}>{data.trigger.trigger_name}</Typography>
        <LinkRow id={id} link={data.link} name={data.trigger.trigger_name} tone="navy" />
      </Box>
    </Box>);
  return data.trigger.schedule_note ? <Tooltip title={data.trigger.schedule_note}>{box}</Tooltip> : box;
}

function LaneBand({ data }) {
  const low = useLowZoom();
  return (
    <Box sx={(th) => ({ width: data.width, height: data.height, borderTop: 1, borderBottom: 1,
      borderColor: th.vars.palette.divider, bgcolor: data.shade ? th.vars.palette.brand.purpleTint : 'transparent' })}>
      <Box sx={(th) => ({ width: LABEL_W - 16, height: '100%', px: 1.5, py: 1.25, borderRight: 1, borderColor: th.vars.palette.divider,
        visibility: low ? 'hidden' : 'visible' })}>
        <Typography sx={(th) => ({ fontSize: 10.5, fontWeight: 600, color: th.vars.palette.brand.muted, textTransform: 'uppercase',
          letterSpacing: '0.06em' })}>{data.kind}</Typography>
        <Typography sx={{ fontSize: 13, fontWeight: 700, lineHeight: 1.3 }}>{data.title}</Typography>
        {data.subtitle && <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>{data.subtitle}</Typography>}
      </Box>
    </Box>
  );
}

/** A data store as the mockup draws it: an open-ended teal box, the entity's code under its name. */
function StoreBox({ id, data, selected }) {
  const low = useLowZoom();
  return (
    <Box aria-label={t('processes.dfdStore')} sx={(th) => {
      const c = selected ? th.vars.palette.brand.ftcViolet : th.vars.palette.brand.teal;
      return { position: 'relative', width: data.size.w, minHeight: data.size.h, display: 'flex', alignItems: 'stretch',
        bgcolor: th.vars.palette.background.paper, backgroundImage: `linear-gradient(${th.vars.palette.brand.tealTint}, ${th.vars.palette.brand.tealTint})`,
        borderTop: `1.5px solid ${c}`, borderBottom: `1.5px solid ${c}`, borderLeft: `1.5px solid ${c}`,
        boxShadow: selected ? `0 0 0 4px ${th.vars.palette.brand.purpleTint}` : 'none' };
    }}>
      <Ends />
      <Box aria-hidden sx={(th) => ({ width: 14, flexShrink: 0, borderRight: `1.5px solid ${th.vars.palette.brand.teal}` })} />
      <Box sx={{ px: 1.25, minWidth: 0, display: 'flex', flexDirection: 'column', justifyContent: 'center',
        visibility: low ? 'hidden' : 'visible' }}>
        <Typography sx={{ fontSize: 15, fontWeight: 600, lineHeight: 1.25, overflowWrap: 'anywhere' }}>{data.store.de_name}</Typography>
        <Code tone="teal" sx={{ fontSize: 11.5 }}>{data.store.de_number}</Code>
        <LinkRow id={id} link={data.link} name={data.store.de_name} tone="teal" />
      </Box>
      {data.crossArea && (
        <NodeFlag tone="teal" title={t('processes.dfdCrossAreaHelp')}>{t('processes.dfdCrossArea')}</NodeFlag>)}
    </Box>
  );
}

/** An outside party: navy, heavy-edged, its kind as a small-caps eyebrow. */
function PartyBox({ id, data, selected }) {
  const low = useLowZoom();
  return (
    <Box aria-label={t('processes.dfdParty')} sx={(th) => ({ ...nodeFrame(th, 'navy', { selected, radius: 6 }), borderWidth: 2.5,
      width: data.size.w, minHeight: data.size.h, px: 1.25, py: 0.75, bgcolor: th.vars.palette.background.subtle })}>
      <Ends />
      <Box sx={{ visibility: low ? 'hidden' : 'visible' }}>
        <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75 }}>
          <Typography sx={(th) => ({ fontSize: 10, fontWeight: 700, letterSpacing: '0.08em', color: th.vars.palette.brand.muted,
            textTransform: 'uppercase', whiteSpace: 'nowrap', flexGrow: 1 })}>{t('processes.dfdParty')}</Typography>
          <Code tone="navy" sx={{ fontSize: 11 }}>{data.party.ext_number}</Code>
        </Box>
        <Typography sx={{ fontSize: 15, fontWeight: 700, lineHeight: 1.25, overflowWrap: 'anywhere' }}>{data.party.ext_name}</Typography>
        <LinkRow id={id} link={data.link} name={data.party.ext_name} tone="navy" />
      </Box>
    </Box>
  );
}

/** Inside the canvas: hands the page React Flow's screen → diagram converter, for a line's drop point. */
function FlowPoint({ into }) {
  const { screenToFlowPosition } = useReactFlow();
  useEffect(() => { into.current = screenToFlowPosition; }, [into, screenToFlowPosition]);
  return null;
}

const NODE_TYPES = { step: StepBox, store: StoreBox, party: PartyBox, trigger: TriggerDot, connector: ConnectorBox, decision: DecisionBox, caseEnd: CaseEndBox,
  lane: LaneBand };
const EDGE_TYPES = { dfd: DfdEdge };

const laneTitle = (lane) => (lane.kind === 'UNASSIGNED' ? t('processes.laneUnassigned')
  : lane.name ?? lane.code);

// One list per element of the chart's DFD rule (D-70); a list whose element is off the rule is empty.
const RULE_GAPS = ['missing_input', 'missing_data_in', 'missing_output', 'missing_order'];

/** Each step's gaps: the report keys of the rule elements it misses ('missing_input', …), or absent. */
function gapsOf(g) {
  const out = new Map();
  for (const k of RULE_GAPS) {
    for (const r of g.completeness[k] ?? []) out.set(r.bfc_node_id, [...(out.get(r.bfc_node_id) ?? []), k]);
  }
  return out;
}

/** One row per flow (criterion 9): from, to, data, kind; then one per case of a condition. */
function DfdTable({ g }) {
  const step = new Map(g.processes.map((n) => [stepNode(n.bfc_node_id), `${n.hier_code} ${n.node_name}`]));
  const store = new Map(g.stores.map((s) => [storeNode(s.data_entity_id), `${s.de_number} ${s.de_name}`]));
  const party = new Map(g.externals.map((x) => [partyNode(x.external_entity_id), `${x.ext_number} ${x.ext_name}`]));
  const trig = new Map(g.triggers.map((x) => [trigNode(x.process_trigger_id), x.trigger_name]));
  const lane = new Map(g.lanes.map((l) => [l.lane_key, laneTitle(l)]));
  const laneOf = new Map(g.processes.map((p) => [stepNode(p.bfc_node_id), lane.get(p.lane_key)]));
  const name = (id) => step.get(id) ?? store.get(id) ?? party.get(id) ?? trig.get(id) ?? id;
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <Table size="small">
        <TableHead><TableRow>
          <TableCell>{t('processes.flowFrom')}</TableCell><TableCell>{t('processes.flowTo')}</TableCell>
          <TableCell>{t('processes.dfdFlowData')}</TableCell><TableCell>{t('processes.dfdFlowKind')}</TableCell>
          <TableCell>{t('processes.dfdLane')}</TableCell>
        </TableRow></TableHead>
        <TableBody>
          {g.flows.map((f, i) => {
            const [from, to] = f.direction === 'I' ? [farNode(f), stepNode(f.bfc_node_id)] : [stepNode(f.bfc_node_id), farNode(f)];
            return (
              <TableRow key={flowId(f, i)}>
                <TableCell>{name(from)}</TableCell><TableCell>{name(to)}</TableCell>
                <TableCell>{f.kind === 'TRIGGER' ? '' : f.label ?? ''}</TableCell><TableCell>{t(`processes.dfdKind.${f.kind}`)}</TableCell>
                <TableCell>{laneOf.get(stepNode(f.bfc_node_id)) ?? ''}</TableCell>
              </TableRow>
            );
          })}
          {g.decisions.flatMap((d) => d.cases.map((c) => (
            <TableRow key={`c${c.bfc_node_case_id}`}>
              <TableCell>{name(stepNode(d.bfc_node_id))}</TableCell>
              <TableCell>{c.next_node ? `${c.next_node.hier_code} ${c.next_node.node_name}` : t('processes.after.endsHere')}</TableCell>
              <TableCell>{`${d.question} ${c.case_label}`}</TableCell><TableCell>{t('processes.dfdKind.CASE')}</TableCell>
              <TableCell>{laneOf.get(stepNode(d.bfc_node_id)) ?? ''}</TableCell>
            </TableRow>)))}
        </TableBody>
      </Table>
    </Box>
  );
}

/** A flow end as a code + name row with its direction (relative to the step). */
function FlowRow({ code, tone, name, direction, onClick }) {
  return (
    <ListRow onClick={onClick} sx={{ py: 1 }}>
      {code && <Code tone={tone} sx={{ fontSize: 12 }}>{code}</Code>}
      <Typography sx={{ fontSize: 13.5, flexGrow: 1, minWidth: 0, wordBreak: 'break-word' }}>{name}</Typography>
      <Tag tone={direction === 'I' ? 'navy' : 'purple'} sx={{ height: 22 }}>{t(`processes.dfdDir.${direction}`)}</Tag>
    </ListRow>
  );
}

/** What a condition says about a step: where it comes from and, after it, the question and where each answer leads. */
function StepCases({ g, step, onSelect, projectId }) {
  const navigate = useNavigate();
  const drawn = new Map(g.processes.map((p) => [p.bfc_node_id, p]));
  const own = g.decisions.find((d) => d.bfc_node_id === step.bfc_node_id);
  const came = [...g.arrivals.filter((a) => a.to_bfc_node_id === step.bfc_node_id).map((a) => ({ ref: a.from_node, answer: a.case_label })),
    ...g.decisions.flatMap((d) => d.cases.filter((c) => c.next_node?.bfc_node_id === step.bfc_node_id)
      .map((c) => ({ ref: drawn.get(d.bfc_node_id), answer: c.case_label })))];
  const row = (key, ref, answer) => (
    <ListRow key={key} sx={{ py: 1 }} onClick={!ref ? undefined : () => (drawn.has(ref.bfc_node_id) ? onSelect(stepNode(ref.bfc_node_id))
      : navigate(links.node(projectId, ref.bfc_node_id, ref.bfc_set_code)))}>
      <Tag tone="purple" sx={{ height: 'auto', minHeight: 22, py: 0.25, whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{answer}</Tag>
      <Typography sx={{ fontSize: 13.5, flexGrow: 1, minWidth: 0, wordBreak: 'break-word' }}>{ref ? `${ref.hier_code} ${ref.node_name}` : t('processes.after.endsHere')}</Typography>
    </ListRow>);
  const list = (rows) => <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>{rows}</Box>;
  return (
    <>
      {came.length > 0 && <><SectionLabel>{t('processes.dfdComesFrom')}</SectionLabel>{list(came.map((c, i) => row(`f${i}`, c.ref, c.answer)))}</>}
      {own && (<>
        <SectionLabel>{t('processes.after.title')}</SectionLabel>
        <Typography sx={{ fontSize: 14, fontWeight: 600, wordBreak: 'break-word' }}>{own.question}</Typography>
        {list(own.cases.map((c) => row(c.bfc_node_case_id, c.next_node, c.case_label)))}
      </>)}
    </>
  );
}

/** The right-hand panel: the selected box's facts, or — with nothing selected — the diagram's summary. */
function Inspector({ g, sel, onSelect, projectId, canEdit, canDraw, inParts }) {
  const navigate = useNavigate();
  const gaps = gapsOf(g);
  const close = <IconButton size="small" aria-label={t('processes.dfdCloseInspector')} onClick={() => onSelect(null)}>
    <CloseRounded fontSize="small" /></IconButton>;
  const stepOf = new Map(g.processes.map((p) => [stepNode(p.bfc_node_id), p]));
  const storeOf = new Map(g.stores.map((s) => [storeNode(s.data_entity_id), s]));
  const partyOf = new Map(g.externals.map((x) => [partyNode(x.external_entity_id), x]));
  const trigOf = new Map(g.triggers.map((x) => [trigNode(x.process_trigger_id), x]));
  const laneOf = new Map(g.lanes.map((l) => [l.lane_key, l]));

  const step = sel && stepOf.get(sel);
  if (step) {
    const lane = laneOf.get(step.lane_key);
    const flows = g.flows.filter((f) => f.bfc_node_id === step.bfc_node_id);
    const gap = gaps.get(step.bfc_node_id);
    const end = (f) => {
      const id = farNode(f);
      if (f.kind === 'STORE') { const s = storeOf.get(id); return { code: s?.de_number, tone: 'teal', name: s?.de_name ?? f.label }; }
      if (f.kind === 'EXTERNAL') {
        const x = partyOf.get(id);
        return { code: x?.ext_number, tone: 'navy', name: f.label ? `${x?.ext_name} · ${f.label}` : x?.ext_name };
      }
      return { code: null, tone: 'muted', name: `${t('processes.dfdTrigger')} · ${f.label}` };
    };
    return (
      <Card title={t('processes.dfdInspectStep', { code: step.hier_code })} action={close}>
        <Box>
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            <Code tone="muted">{step.hier_code}</Code>
            {step.br_number && <Code tone="purple">{step.br_number}</Code>}
          </Box>
          <Typography sx={{ fontSize: 20, fontWeight: 700, mt: 0.5, wordBreak: 'break-word' }}>{step.node_name}</Typography>
          {step.data_processing_desc && (
            <Typography sx={{ fontSize: 13.5, color: 'text.secondary', mt: 0.5, whiteSpace: 'pre-wrap' }}>{step.data_processing_desc}</Typography>)}
        </Box>
        <Divider />
        <SectionLabel>{t('processes.dfdDataUsed')}</SectionLabel>
        {flows.length === 0 && <Typography sx={{ fontSize: 13.5, color: 'text.secondary' }}>{t('processes.dfdNoData')}</Typography>}
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          {flows.map((f, i) => {
            const e = end(f);
            return <FlowRow key={`${flowId(f, i)}`} {...e} direction={f.direction} onClick={() => onSelect(farNode(f))} />;
          })}
        </Box>
        <StepCases g={g} step={step} onSelect={onSelect} projectId={projectId} />
        <SectionLabel>{t('processes.dfdLane')}</SectionLabel>
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
          <Tag tone="neutral">{t(`processes.performer.kind.${lane?.kind ?? 'UNASSIGNED'}`)}</Tag>
          {lane && lane.kind !== 'UNASSIGNED' && <Typography sx={{ fontSize: 14 }}>{laneTitle(lane)}</Typography>}
        </Box>
        {step.systems.length > 0 && (<>
          <SectionLabel>{t('processes.dfdSystems')}</SectionLabel>
          <Box sx={{ display: 'flex', gap: 0.75, flexWrap: 'wrap' }}>
            {step.systems.map((a) => <Tag key={a.application_id} tone="navy">{`${a.application_code} ${a.application_name}`}</Tag>)}
          </Box>
        </>)}
        <SectionLabel>{t('processes.dfdChecks')}</SectionLabel>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          {!gap && <Status tone="ok" size="sm">{t('processes.dfdChecksOk')}</Status>}
          {(gap ?? []).map((k) => <Status key={k} tone="caution" size="sm">{t(`processes.gap.${k}`)}</Status>)}
          {/* D-70: a recommended element outside the rule is information here, never a gap */}
          {(g.completeness.advised?.[step.bfc_node_id] ?? []).map((c) => (
            <Status key={c} tone="neutral" size="sm" sx={{ whiteSpace: 'normal', height: 'auto', py: 0.25 }}>{t('processes.dfdAdvised', { what: t(`processes.dfdLight.element.${c}`) })}</Status>))}
        </Box>
        <Button variant="contained" fullWidth sx={{ mt: 1 }}
          onClick={() => navigate(links.node(projectId, step.bfc_node_id, step.bfc_set_code))}>{t('processes.dfdOpenStep')}</Button>
      </Card>
    );
  }

  // A store, a party or a trigger: who uses it, and how.
  const far = sel && (storeOf.get(sel) ?? partyOf.get(sel) ?? trigOf.get(sel));
  if (far) {
    const store = storeOf.get(sel);
    const party = partyOf.get(sel);
    const trig = trigOf.get(sel);
    const uses = g.flows.filter((f) => farNode(f) === sel);
    const kindKey = store ? 'processes.dfdStore' : party ? 'processes.dfdParty' : 'processes.dfdTrigger';
    return (
      <Card title={t(kindKey)} action={close}>
        <Box>
          {store && <Code tone="teal">{store.de_number}</Code>}
          {party && <Code tone="navy">{party.ext_number}</Code>}
          {trig && <Tag tone="neutral">{t(`processes.trigger.kind.${trig.trigger_kind}`)}</Tag>}
          <Typography sx={{ fontSize: 20, fontWeight: 700, mt: 0.5, wordBreak: 'break-word' }}>
            {store?.de_name ?? party?.ext_name ?? trig?.trigger_name}</Typography>
          {trig?.schedule_note && <Typography sx={{ fontSize: 13.5, color: 'text.secondary', mt: 0.5 }}>{trig.schedule_note}</Typography>}
          {store && g.cross_area.includes(store.data_entity_id) && (
            <Tooltip title={t('processes.dfdCrossAreaHelp')}><Box component="span" sx={{ display: 'inline-flex', mt: 1 }}>
              <Tag tone="teal">{t('processes.dfdCrossArea')}</Tag></Box></Tooltip>)}
        </Box>
        <Divider />
        <SectionLabel>{t('processes.dfdUsedBy')}</SectionLabel>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          {uses.map((f, i) => {
            const p = stepOf.get(stepNode(f.bfc_node_id));
            return <FlowRow key={flowId(f, i)} code={p?.hier_code} tone="muted" name={p?.node_name} direction={f.direction}
              onClick={() => onSelect(stepNode(f.bfc_node_id))} />;
          })}
        </Box>
        {store && (
          <Button variant="contained" fullWidth component={RouterLink} to={links.entity(projectId, store.data_entity_id)}
            sx={{ mt: 1 }}>{t('processes.dfdOpenEntity')}</Button>)}
      </Card>
    );
  }

  // Nothing selected: the diagram's summary — its chart, its lanes and its gaps.
  const gapSteps = g.processes.filter((p) => gaps.has(p.bfc_node_id));
  return (
    <Card title={t('processes.dfdSummary')}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
        <Tag tone="purple">{t(`processes.chart.${g.scope.bfc_set_code}`)}</Tag>
      </Box>
      <SectionLabel>{t('processes.dfdLane')}</SectionLabel>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
        {g.lanes.map((l) => (
          <Box key={l.lane_key} sx={{ display: 'flex', alignItems: 'baseline', gap: 1 }}>
            <Typography sx={{ fontSize: 13.5, flexGrow: 1, minWidth: 0, wordBreak: 'break-word' }}>{laneTitle(l)}</Typography>
            <Code tone="muted" sx={{ fontSize: 12 }}>{g.processes.filter((p) => p.lane_key === l.lane_key).length}</Code>
          </Box>))}
      </Box>
      <SectionLabel>{t('processes.dfdChecks')}</SectionLabel>
      {gapSteps.length === 0 ? <Status tone="ok" size="sm">{t('processes.gapsNone')}</Status> : (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('processes.dfdGapsAlert', { n: gapSteps.length })}</Typography>
          {gapSteps.map((p) => (
            <ListRow key={p.bfc_node_id} onClick={() => onSelect(stepNode(p.bfc_node_id))}
              sx={{ py: 1, flexDirection: 'column', alignItems: 'flex-start', gap: 0.5 }}>
              <Box sx={{ display: 'flex', gap: 1, alignItems: 'baseline', minWidth: 0 }}>
                <Code tone="muted" sx={{ fontSize: 12 }}>{p.hier_code}</Code>
                <Typography sx={{ fontSize: 13.5, minWidth: 0 }}>{p.node_name}</Typography>
              </Box>
              <Status tone="caution" size="sm">{gapText(gaps.get(p.bfc_node_id))}</Status>
            </ListRow>))}
        </Box>)}
      <Divider />
      <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
        {t(canDraw ? 'processes.draw.inspectHelp' : canEdit ? 'processes.dfdInspectHelp' : 'processes.dfdInspectHelpReadOnly')}
        {canDraw && inParts && ` ${t('processes.dfdPartsDrawHelp')}`}</Typography>
    </Card>
  );
}

/**
 * The data flow diagram of one parent node, on the shared canvas. Read-only apart from placing boxes.
 * `frame` lays out the parts — the roll-up route wraps them in a page of their own, the DFD screen
 * (D-54) puts them beside its list — so there is one diagram, drawn one way (law 8).
 */
export function DfdView({ projectId, nodeId, frame, chartLabel = t('processes.backToChart'), container = false }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const theme = useTheme();
  const canEdit = useCanEdit();
  const comps = useComponents(projectId);
  const graphKey = keys.dfdGraph(projectId, nodeId);
  const q = useQuery({ queryKey: graphKey, queryFn: () => dfdApi.graph(nodeId) });
  const g = q.data;
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [baseEdges, setBaseEdges] = useState([]);
  const [view, setView] = useState('diagram');
  const [showOrder, setShowOrder] = useState(false);
  const [layoutError, setLayoutError] = useState('');
  const [confirmReset, setConfirmReset] = useState(false);
  const [sel, setSel] = useState(null);
  const selRef = useRef(sel);
  selRef.current = sel;
  const palette = theme.vars.palette;
  const family = theme.typography.fontFamily;
  const [settled, setSettled] = useState(0);
  // A long diagram is drawn in parts (HR-6). The part shown is the one that holds the step last gone to or drawn on: a
  // change of the data can move the steps to other parts, and the page follows them.
  const parts = useMemo(() => (g ? splitParts(g) : null), [g]);
  const [atStep, setAtStep] = useState(null);
  const part = parts?.partOf.get(atStep) ?? 0;
  const [drawn, setDrawn] = useState('');
  useEffect(() => {
    if (!g) return undefined;
    let live = true;
    // Boxes are sized from their text, so the page's font has to be there first.
    document.fonts.ready.then(() => buildLayout(g, { parts, part, showOrder, gapOf: gapsOf(g), family,
      laneData: (lane) => ({ kind: t(`processes.performer.kind.${lane.kind}`), title: laneTitle(lane), subtitle: lane.unit_name }) }))
      .then((r) => {
        if (!live) return;
        setNodes(r.nodes.map((n) => (n.id === selRef.current ? { ...n, selected: true } : n)));
        setBaseEdges(r.edges);
        setDrawn(`${nodeId}:${part}`);
        setLayoutError('');
      })
      .catch((err) => { if (live) setLayoutError(err.message); });
    return () => { live = false; };
  }, [g, parts, part, nodeId, setNodes, showOrder, family]);
  const edges = useMemo(() => styleEdges(baseEdges, palette, sel, edgeLook), [baseEdges, palette, sel]);

  // A new node (another scope) starts with nothing selected. The inspector's selection owns the
  // ring, whether a click, the inspector or a pane click set it.
  useEffect(() => { setSel(null); setAtStep(null); }, [nodeId]);
  const goTo = useCallback((to, id) => { setAtStep(parts.stepIn(to)); setSel(id); }, [parts]);
  /** Select a box from the panel: one that is not in this part, not even as a connector, is shown in its own. */
  const pick = (id) => {
    if (id && !nodesRef.current.some((n) => n.id === id) && parts.partOf.has(id)) goTo(parts.partOf.get(id), id);
    else setSel(id);
  };
  useEffect(() => {
    setNodes((ns) => ns.map((n) => (Boolean(n.selected) === (n.id === sel) ? n : { ...n, selected: n.id === sel })));
  }, [sel, setNodes]);

  // As on the flow: positions save when a move ends, through the one shared hook (§14.6).
  // A read-only user places nothing (the hook ignores their moves).
  const nodesRef = useRef(nodes);
  nodesRef.current = nodes;
  const layout = useLayoutSave({
    projectId, diagramType: DIAGRAM, scopeKey: nodeId, canEdit,
    getNode: (id) => nodesRef.current.find((n) => n.id === id),
    toItem: (n) => (n.data?.object && n.position
      ? { ...n.data.object, x: Math.round(n.position.x), y: Math.round(n.position.y) } : null),
    onError: (err) => setLayoutError(errorText(err, t('common.saveFailed'))),
  });
  // D-65 (13d): drawing — an editor, on the diagram view, on a chart whose DFD component is on (§7.4).
  const canDraw = Boolean(g) && canEdit && view === 'diagram'
    && comps.isOn(g.scope.bfc_set_code === 'AS_IS' ? 'AS_IS' : 'TO_BE_DFD');
  const showStep = useCallback((id) => { setAtStep(id); setSel(id); }, []);
  const getNodes = useCallback(() => nodesRef.current, []);
  const flowPoint = useRef(null);
  const toFlow = useCallback(() => flowPoint.current, []);
  const draw = useDfdDraw({ projectId, g, canDraw, getNodes, toFlow, layout, onDrawn: showStep });
  const { clearNotice } = draw;
  useEffect(() => { clearNotice(); }, [nodeId, clearNotice]);

  const handleNodesChange = useCallback((changes) => {
    onNodesChange(changes);
    // A condition's boxes go where their process goes.
    for (const c of changes) {
      const was = c.type === 'position' && c.position && nodesRef.current.find((n) => n.id === c.id)?.position;
      const by = was && { x: c.position.x - was.x, y: c.position.y - was.y };
      if (by && (by.x || by.y)) {
        setNodes((ns) => ns.map((n) => (n.data.follows === c.id ? { ...n, position: { x: n.position.x + by.x, y: n.position.y + by.y } } : n)));
      }
    }
    layout.onChanges(changes);
    if (changes.some((c) => c.type === 'position' && !c.dragging)) setSettled((n) => n + 1);
  }, [onNodesChange, setNodes, layout]);
  // A box that has come to rest may open or block another line's straight way.
  useEffect(() => { if (settled) setBaseEdges((es) => markClear(es, nodesRef.current)); }, [settled]);

  const reset = useMutation({
    mutationFn: () => layoutApi.reset(projectId, DIAGRAM, nodeId),
    onMutate: () => layout.discard(),           // a queued move must not re-pin after the reset (sara L3)
    onSuccess: () => { setConfirmReset(false); qc.invalidateQueries({ queryKey: graphKey }); },
    onError: (err) => { setConfirmReset(false); setLayoutError(errorText(err, t('common.saveFailed'))); },
  });

  // A click shows the box in the inspector; a double-click on a step opens it in the chart, where
  // its data in and out is edited (spec 3a: no editing here). The inspector has the same link.
  const onNodeClick = useCallback((_, n) => setSel(n.type === 'lane' ? null : n.data.follows ?? n.id), []);
  const onPaneClick = useCallback(() => setSel(null), []);
  const onNodeDoubleClick = useCallback((_, n) => {
    if (n.type === 'step') navigate(links.node(projectId, n.data.node.bfc_node_id, n.data.node.bfc_set_code));
  }, [navigate, projectId]);

  const title = g ? t('processes.dfdHeading', { name: g.scope.node_name }) : t('processes.dfdTitle');
  const counts = g && t('processes.dfdCounts', { steps: g.processes.length, stores: drawnStores(g).length,
    parties: g.externals.length, triggers: g.triggers.length, flows: g.flows.length })
    + (g.decisions.length ? ` · ${t('processes.dfdDecisions', { n: g.decisions.length })}` : '');
  const eyebrow = g && (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
      <Code tone="purple">{g.scope.hier_code}</Code>
      <Tag tone="purple" sx={{ height: 22 }}>{t(`processes.chart.${g.scope.bfc_set_code}`)}</Tag>
    </Box>);
  const actions = (
    <>
      {/* PS-11: the first launch shows the diagram only; `view` stays 'diagram' */}
      {!isHidden('DFD_TABLE') && (
        <Segmented size="sm" label={t('processes.flowView')} value={view} onChange={setView}
          options={[{ value: 'diagram', label: t('processes.viewDiagram') }, { value: 'table', label: t('processes.viewTable') }]} />)}
      <Button variant="outlined" component={RouterLink} to={links.node(projectId, nodeId, g?.scope.bfc_set_code)}>{chartLabel}</Button>
      <CopyMermaidButton area="processes" disabled={!g} fetchText={() => dfdApi.mermaid(nodeId, showOrder)} />
      {g && <FlowFileButton projectId={projectId} scope={g.scope} canEdit={canEdit} hasSteps={g.processes.some((p) =>      // direct steps only (FI-9): the
        p.hier_code.startsWith(`${g.scope.hier_code}.`)                           // DFD also rolls up deeper ones
        && p.hier_code.split('.').length === g.scope.hier_code.split('.').length + 1)} />}
      {canEdit && (
        <Button color="warning" disabled={!g || reset.isPending}
          onClick={() => setConfirmReset(true)}>{t('processes.resetLayout')}</Button>)}
    </>);
  const content = (
    <>
      {layoutError && <Alert severity="error" sx={{ mb: 2, whiteSpace: 'pre-wrap' }} onClose={() => setLayoutError('')}>{layoutError}</Alert>}
      {g && g.processes.length === 0 && <Alert severity="info">{t('processes.dfdNoSteps')}</Alert>}
      {g && g.processes.length > 0 && g.flows.length === 0 && (
        <Alert severity="info" sx={{ mb: 2 }}>{t(canDraw ? 'processes.draw.noFlows' : 'processes.dfdNoFlows')}</Alert>)}
      <DrawNotice notice={draw.notice} onClose={draw.clearNotice} g={g} projectId={projectId} />
      {g && g.processes.length > 0 && (
        <DiagramGrid container={container}>
          <Card bodySx={{ p: 0, gap: 0 }}>
            <CanvasHeader summary={counts} legend={view === 'diagram' && (<>
              <LegendSwatch shape="process" label={t('processes.dfdLegendStep')} />
              <LegendSwatch shape="store" label={t('processes.dfdStore')} />
              <LegendSwatch shape="party" label={t('processes.dfdParty')} />
              <LegendSwatch shape="trigger" label={t('processes.dfdTrigger')} />
              {g.decisions.length + g.arrivals.length > 0 && <LegendSwatch shape="decision" label={t('processes.dfdDecision')} />}
              {parts.count > 1 && <LegendSwatch shape="ghost" label={t('processes.dfdConnector')} />}
              {showOrder && <LegendSwatch shape="order" label={t('processes.dfdLegendOrder')} />}
            </>)}>
              {/* DR13-P4: with no order in the data, the steps stand in chart order — said, never drawn as arrows */}
              {view === 'diagram' && g.order_source === 'CHART' && (
                <Tooltip title={t('processes.dfdChartOrderHelp')}>
                  <Typography component="span" tabIndex={0} sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                    {t('processes.dfdChartOrder')}</Typography>
                </Tooltip>)}
              {view === 'diagram' && g.order_source !== 'CHART' && (
                <FormControlLabel sx={{ mr: 0, '& .MuiFormControlLabel-label': { fontSize: 12.5, color: 'text.secondary' } }}
                  label={t('processes.dfdShowOrder')}
                  control={<Switch size="small" id="dfd-order" checked={showOrder} onChange={(e) => setShowOrder(e.target.checked)} />} />)}
            </CanvasHeader>
            {view === 'diagram' && parts.count > 1 && (
              <Box sx={(th) => ({ px: 2.5, py: 1.25, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap',
                borderBottom: `1px solid ${th.vars.palette.divider}` })}>
                <Segmented size="sm" label={t('processes.dfdParts')} value={part} onChange={(p) => goTo(p, null)}
                  options={Array.from({ length: parts.count }, (_, p) => ({ value: p, label: t('processes.dfdPart', { n: p + 1 }) }))} />
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{t('processes.dfdPartsHelp')}</Typography>
              </Box>)}
            {view === 'diagram' ? (
              <DrawContext.Provider value={canDraw}><PartContext.Provider value={goTo}>
                <ModelCanvas kind="dfd" bare nodes={nodes} edges={edges} nodeTypes={NODE_TYPES} edgeTypes={EDGE_TYPES} height="max(520px, calc(100vh - 330px))"
                  controlsPosition="bottom-right"
                  draggable={canEdit} onNodesChange={handleNodesChange} onNodeClick={onNodeClick} onPaneClick={onPaneClick}
                  onNodeDoubleClick={onNodeDoubleClick} ariaLabel={title} connectable={canDraw}
                  onConnectEnd={canDraw ? draw.onConnectEnd : undefined} onEdgeClick={canDraw ? draw.onEdgeClick : undefined}>
                  <FlowPoint into={flowPoint} />
                  <ReadableFit scope={drawn} selRef={selRef} />
                </ModelCanvas>
              </PartContext.Provider></DrawContext.Provider>
            ) : <Box sx={{ p: 1 }}><DfdTable g={g} /></Box>}
          </Card>
          <Inspector g={g} sel={sel} onSelect={pick} projectId={projectId} canEdit={canEdit} canDraw={canDraw}
            inParts={parts.count > 1} />
        </DiagramGrid>
      )}
      <ConfirmDialog open={confirmReset} title={t('processes.resetLayoutTitle')} body={t('processes.resetLayoutBody')}
        confirmLabel={t('processes.resetLayout')} busy={reset.isPending}
        onClose={() => setConfirmReset(false)} onConfirm={() => reset.mutate()} />
      {draw.dialogs}
    </>);
  return frame({ g, title, eyebrow, actions, content, error: q.error ? errorText(q.error) : '' });
}

/** The roll-up route (processes/:nodeId/dfd): any non-process node's diagram, opened from the chart. */
export default function DfdPage() {
  const { projectId, nodeId } = useParams();
  return (
    <DfdView projectId={projectId} nodeId={nodeId} frame={(f) => (
      <Page title={f.title} subtitle={t('processes.dfdPageHelp')} error={f.error} crumb={f.g?.scope.hier_code}
        eyebrow={f.eyebrow} actions={f.actions}>{f.content}</Page>)} />
  );
}
