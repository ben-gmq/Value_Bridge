/**
 * What the first launch leaves off the screens (Ben 2026-11-17, history §3 PS-5…PS-12; UF-2). Hide, never delete: every
 * table, row and baseline stays, and the server's guards are unchanged. To bring a feature back, delete its line.
 *
 * Project components (EFFORT, ISSUE, RISK, BENEFIT, CHANGE_REQUEST) are also switched off per project, so the
 * control panel stops measuring them; this list keeps their screens out of the rail even where one is still on.
 */
export const HIDDEN = new Set([
  'BR_LINES',        // PS-5: requirement lines — the requirement is its one text
  'RACI',            // PS-6: to-be and as-is roles
  'BR_CRUD',         // PS-8: input / output data replaces the CRUD grid
  'SYSTEM_FLOWS',    // PS-9: system-to-system flows on a requirement
  'PROCESS_DESC',    // PS-10: a process shows its requirement text, not a second description
  'DFD_TABLE',       // PS-11: the DFD is a diagram only
  'EFFORT',          // PS-12 …
  'VOLUME',          //   Time & FTE
  'ISSUE',
  'RISK',
  'BENEFIT',
  'CHANGE_REQUEST',
  'DECISIONS',
  'PHASING',         // UF-2: waves
  'SOLUTION',        // UF-3: requirements and FRs name systems directly; old solutions stay as history
]);

export const isHidden = (key) => HIDDEN.has(key);

// The control rules and reports that only measure a hidden feature go with it.
const ANALYSIS_NEEDS = { priced_diff: 'EFFORT', solution_matrix: 'SOLUTION', risk_register: 'RISK', benefit_gap: 'BENEFIT',
  org_impact_heatmap: 'RACI', stakeholder_engagement: 'RACI' };
export const isAnalysisHidden = (code) => isHidden(ANALYSIS_NEEDS[code]);
