export const HIDDEN = new Set([
  'BR_LINES',
  'RACI',
  'BR_CRUD',
  'SYSTEM_FLOWS',
  'PROCESS_DESC',
  'DFD_TABLE',
  'EFFORT',
  'VOLUME',
  'ISSUE',
  'RISK',
  'BENEFIT',
  'CHANGE_REQUEST',
  'DECISIONS',
  'PHASING',
  'SOLUTION',
]);

export const isHidden = (key) => HIDDEN.has(key);

const ANALYSIS_NEEDS = { priced_diff: 'EFFORT', solution_matrix: 'SOLUTION', risk_register: 'RISK', benefit_gap: 'BENEFIT',
  org_impact_heatmap: 'RACI', stakeholder_engagement: 'RACI' };
export const isAnalysisHidden = (code) => isHidden(ANALYSIS_NEEDS[code]);
