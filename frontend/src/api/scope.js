import { http } from './client';

const d = (p) => p.then((r) => r.data);
const P = (projectId) => `/api/v1/projects/${projectId}`;
const V = '/api/v1';
const asText = { responseType: 'text',
  transformResponse: (data, headers) => (String(headers?.['content-type'] ?? '').includes('json') ? JSON.parse(data) : data) };
const del = (url, rowVersion) => d(http.delete(url, { params: { row_version: rowVersion } }));

export const bfcApi = {
  tree: (projectId, includeRetired = false, bfcSet = 'TO_BE') =>
    d(http.get(`${P(projectId)}/bfc-tree`, { params: { include_retired: includeRetired, bfc_set: bfcSet } })),
  setPerformer: (id, body) => d(http.put(`${V}/bfc-nodes/${id}/performer`, body)),
  triggers: (id) => d(http.get(`${V}/bfc-nodes/${id}/triggers`)),
  linkTrigger: (id, body) => d(http.post(`${V}/bfc-nodes/${id}/triggers`, body)),
  unlinkTrigger: (id, linkId, rowVersion) => del(`${V}/bfc-nodes/${id}/triggers/${linkId}`, rowVersion),
  decision: (id) => d(http.get(`${V}/bfc-nodes/${id}/decision`)),
  setDecision: (id, body) => d(http.put(`${V}/bfc-nodes/${id}/decision`, body)),
  create: (projectId, body) => d(http.post(`${P(projectId)}/bfc-nodes`, body)),
  get: (id) => d(http.get(`${V}/bfc-nodes/${id}`)),
  update: (id, body) => d(http.patch(`${V}/bfc-nodes/${id}`, body)),
  reorder: (id, body) => d(http.patch(`${V}/bfc-nodes/${id}/reorder`, body)),
  markProcess: (id, body) => d(http.patch(`${V}/bfc-nodes/${id}/process`, body)),
  retire: (id, rowVersion) => del(`${V}/bfc-nodes/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/bfc-nodes/${id}/restore`)),
  retirePreview: (id) => d(http.get(`${V}/bfc-nodes/${id}/retire-preview`)),
  retireWithDependents: (id, confirmHash) => d(http.post(`${V}/bfc-nodes/${id}/retire-with-dependents`, { confirm_hash: confirmHash })),
  restoreWithDependents: (id) => d(http.post(`${V}/bfc-nodes/${id}/restore-with-dependents`)),
  stepData: (id) => d(http.get(`${V}/bfc-nodes/${id}/data-entities`)),
  linkStepData: (id, body) => d(http.post(`${V}/bfc-nodes/${id}/data-entities`, body)),
  unlinkStepData: (id, linkId, rowVersion) => del(`${V}/bfc-nodes/${id}/data-entities/${linkId}`, rowVersion),
  roles: (id) => d(http.get(`${V}/bfc-nodes/${id}/org-roles`)),
  linkRole: (id, body) => d(http.post(`${V}/bfc-nodes/${id}/org-roles`, body)),
  unlinkRole: (id, linkId, rowVersion) => del(`${V}/bfc-nodes/${id}/org-roles/${linkId}`, rowVersion),
  flows: (id) => d(http.get(`${V}/bfc-nodes/${id}/external-flows`)),
  volume: (id) => d(http.get(`${V}/bfc-nodes/${id}/volume`)),
  setVolume: (id, body) => d(http.patch(`${V}/bfc-nodes/${id}/volume`, body)),
  linkFlow: (id, body) => d(http.post(`${V}/bfc-nodes/${id}/external-flows`, body)),
  unlinkFlow: (id, linkId, rowVersion) => del(`${V}/bfc-nodes/${id}/external-flows/${linkId}`, rowVersion),
  apps: (id) => d(http.get(`${V}/bfc-nodes/${id}/applications`)),
  linkApp: (id, body) => d(http.post(`${V}/bfc-nodes/${id}/applications`, body)),
  editAppLink: (id, linkId, body) => d(http.patch(`${V}/bfc-nodes/${id}/applications/${linkId}`, body)),
  unlinkApp: (id, linkId, rowVersion) => del(`${V}/bfc-nodes/${id}/applications/${linkId}`, rowVersion),
};

export const brApi = {
  list: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/business-requirements`, { params: { include_retired: includeRetired } })),
  get: (id) => d(http.get(`${V}/business-requirements/${id}`)),
  update: (id, body) => d(http.patch(`${V}/business-requirements/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/business-requirements/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/business-requirements/${id}/restore`)),
  data: (id) => d(http.get(`${V}/business-requirements/${id}/data-entities`)),
  linkData: (id, body) => d(http.post(`${V}/business-requirements/${id}/data-entities`, body)),
  unlinkData: (id, linkId, rowVersion) => del(`${V}/business-requirements/${id}/data-entities/${linkId}`, rowVersion),
  roles: (id) => d(http.get(`${V}/business-requirements/${id}/org-roles`)),
  linkRole: (id, body) => d(http.post(`${V}/business-requirements/${id}/org-roles`, body)),
  unlinkRole: (id, linkId, rowVersion) => del(`${V}/business-requirements/${id}/org-roles/${linkId}`, rowVersion),
  solutions: (id) => d(http.get(`${V}/business-requirements/${id}/solutions`)),
  linkSolution: (id, body) => d(http.post(`${V}/business-requirements/${id}/solutions`, body)),
  editSolutionLink: (id, linkId, body) => d(http.patch(`${V}/business-requirements/${id}/solutions/${linkId}`, body)),
  unlinkSolution: (id, linkId, rowVersion) => del(`${V}/business-requirements/${id}/solutions/${linkId}`, rowVersion),
  systems: (id) => d(http.get(`${V}/business-requirements/${id}/applications`)),
  addSystem: (id, body) => d(http.post(`${V}/business-requirements/${id}/applications`, body)),
  updateSystem: (id, linkId, body) => d(http.patch(`${V}/business-requirements/${id}/applications/${linkId}`, body)),
  removeSystem: (id, linkId, rowVersion) => del(`${V}/business-requirements/${id}/applications/${linkId}`, rowVersion),
  flows: (id) => d(http.get(`${V}/business-requirements/${id}/flows`)),
  addFlow: (id, body) => d(http.post(`${V}/business-requirements/${id}/flows`, body)),
  updateFlow: (id, flowId, body) => d(http.patch(`${V}/business-requirements/${id}/flows/${flowId}`, body)),
  removeFlow: (id, flowId, rowVersion) => del(`${V}/business-requirements/${id}/flows/${flowId}`, rowVersion),
  flowsToFr: (id, body) => d(http.post(`${V}/business-requirements/${id}/flows/interface-fr`, body)),
  grid: (id) => d(http.get(`${V}/business-requirements/${id}/data-grid`)),
  saveGrid: (id, body) => d(http.put(`${V}/business-requirements/${id}/data-grid`, body)),
  lines: (id, includeRetired = false) => d(http.get(`${V}/business-requirements/${id}/lines`, { params: { include_retired: includeRetired } })),
  addLine: (id, body) => d(http.post(`${V}/business-requirements/${id}/lines`, body)),
  editLine: (id, lineId, body) => d(http.patch(`${V}/business-requirements/${id}/lines/${lineId}`, body)),
  orderLines: (id, lines) => d(http.put(`${V}/business-requirements/${id}/lines/order`, { lines })),
  retireLine: (id, lineId, rowVersion) => del(`${V}/business-requirements/${id}/lines/${lineId}`, rowVersion),
  restoreLine: (id, lineId) => d(http.patch(`${V}/business-requirements/${id}/lines/${lineId}/restore`)),
};

export const solutionApi = {
  list: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/solutions`, { params: { include_retired: includeRetired } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/solutions`, body)),
  get: (id) => d(http.get(`${V}/solutions/${id}`)),
  update: (id, body) => d(http.patch(`${V}/solutions/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/solutions/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/solutions/${id}/restore`)),
  brs: (id) => d(http.get(`${V}/solutions/${id}/business-requirements`)),
  frs: (id) => d(http.get(`${V}/solutions/${id}/function-requirements`)),
  apps: (id) => d(http.get(`${V}/solutions/${id}/applications`)),
  allocate: (id, body) => d(http.post(`${V}/solutions/${id}/applications`, body)),
  editAllocation: (id, linkId, body) => d(http.patch(`${V}/solutions/${id}/applications/${linkId}`, body)),
  unallocate: (id, linkId, rowVersion) => del(`${V}/solutions/${id}/applications/${linkId}`, rowVersion),
};

export const frApi = {
  list: (projectId, { includeRetired = false, unlinked = false, unassigned = false } = {}) =>
    d(http.get(`${P(projectId)}/function-requirements`, { params: { include_retired: includeRetired, unlinked, unassigned } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/function-requirements`, body)),
  get: (id) => d(http.get(`${V}/function-requirements/${id}`)),
  update: (id, body) => d(http.patch(`${V}/function-requirements/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/function-requirements/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/function-requirements/${id}/restore`)),
  brs: (id) => d(http.get(`${V}/function-requirements/${id}/business-requirements`)),
  ofBr: (brId) => d(http.get(`${V}/business-requirements/${brId}/function-requirements`)),
  linkToBr: (brId, body) => d(http.post(`${V}/business-requirements/${brId}/function-requirements`, body)),
  editBrLink: (brId, linkId, body) => d(http.patch(`${V}/business-requirements/${brId}/function-requirements/${linkId}`, body)),
  unlinkFromBr: (brId, linkId, rowVersion) => del(`${V}/business-requirements/${brId}/function-requirements/${linkId}`, rowVersion),
};

export const dataApi = {
  list: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/data-entities`, { params: { include_retired: includeRetired } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/data-entities`, body)),
  get: (id) => d(http.get(`${V}/data-entities/${id}`)),
  update: (id, body) => d(http.patch(`${V}/data-entities/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/data-entities/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/data-entities/${id}/restore`)),
  usedBy: (id) => d(http.get(`${V}/data-entities/${id}/business-requirements`)),
  fields: (id, includeRetired = false) => d(http.get(`${V}/data-entities/${id}/fields`, { params: { include_retired: includeRetired } })),
  createField: (id, body) => d(http.post(`${V}/data-entities/${id}/fields`, body)),
  updateField: (fieldId, body) => d(http.patch(`${V}/data-fields/${fieldId}`, body)),
  retireField: (fieldId, rowVersion) => del(`${V}/data-fields/${fieldId}`, rowVersion),
  restoreField: (fieldId) => d(http.patch(`${V}/data-fields/${fieldId}/restore`)),
};

export const partyApi = {
  list: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/external-entities`, { params: { include_retired: includeRetired } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/external-entities`, body)),
  update: (id, body) => d(http.patch(`${V}/external-entities/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/external-entities/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/external-entities/${id}/restore`)),
};

export const stakeholderApi = {
  list: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/stakeholders`, { params: { include_retired: includeRetired } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/stakeholders`, body)),
  update: (id, body) => d(http.patch(`${V}/stakeholders/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/stakeholders/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/stakeholders/${id}/restore`)),
};

export const issueApi = {
  list: (projectId, params = {}) => d(http.get(`${P(projectId)}/issues`, { params })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/issues`, body)),
  get: (id) => d(http.get(`${V}/issues/${id}`)),
  update: (id, body) => d(http.patch(`${V}/issues/${id}`, body)),
  resolve: (id, body) => d(http.post(`${V}/issues/${id}/resolve`, body)),
  reopen: (id, body) => d(http.post(`${V}/issues/${id}/reopen`, body)),
  retire: (id, rowVersion) => del(`${V}/issues/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/issues/${id}/restore`)),
  brs: (id) => d(http.get(`${V}/issues/${id}/brs`)),
  link: (id, brId) => d(http.post(`${V}/issues/${id}/brs`, { br_id: brId })),
  unlink: (id, linkId, rowVersion) => del(`${V}/issues/${id}/brs/${linkId}`, rowVersion),
  dashboard: (projectId) => d(http.get(`${P(projectId)}/issue-dashboard`)),
};

export const reportApi = {
  traceability: (projectId) => d(http.get(`${P(projectId)}/traceability`)),
  coverage: (projectId) => d(http.get(`${P(projectId)}/coverage`)),
  solutionMatrix: (projectId) => d(http.get(`${P(projectId)}/solution-matrix`)),
  applicationGap: (projectId, level) => d(http.get(`${P(projectId)}/application-gap`, { params: { level } })),
  printStamp: (projectId, params) => d(http.get(`${P(projectId)}/print-stamp`, { params })),
};

export const controlApi = {
  panel: (projectId) => d(http.get(`${P(projectId)}/control-panel`)),
  rules: (projectId) => d(http.get(`${P(projectId)}/control-rules`)),
  update: (projectId, analysisCode, body) => d(http.patch(`${P(projectId)}/control-rules/${analysisCode}`, body)),
  volatility: (projectId) => d(http.get(`${P(projectId)}/requirement-volatility`)),
  dataMigration: (projectId) => d(http.get(`${P(projectId)}/data-migration`)),
  orgImpact: (projectId) => d(http.get(`${P(projectId)}/org-impact`)),
  engagement: (projectId) => d(http.get(`${P(projectId)}/stakeholder-engagement`)),
  changeIntensity: (projectId) => d(http.get(`${P(projectId)}/change-intensity`)),
  masterData: (projectId) => d(http.get(`${P(projectId)}/master-data`)),
  houseDefaults: () => d(http.get(`${V}/control-rules/defaults`)),
  updateHouseDefault: (analysisCode, body) => d(http.patch(`${V}/control-rules/defaults/${analysisCode}`, body)),
  resetPreview: (projectId) => d(http.get(`${P(projectId)}/control-rules/reset-preview`)),
  reset: (projectId, body) => d(http.post(`${P(projectId)}/control-rules/reset`, body)),
};

export const decisionApi = {
  list: (projectId, params = {}) => d(http.get(`${P(projectId)}/decisions`, { params })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/decisions`, body)),
  get: (id) => d(http.get(`${V}/decisions/${id}`)),
};

export const changeApi = {
  list: (projectId, params = {}) => d(http.get(`${P(projectId)}/change-requests`, { params })),
  unagreed: (projectId) => d(http.get(`${P(projectId)}/change-requests/unagreed-edits`)),
  summary: (projectId) => d(http.get(`${P(projectId)}/change-requests/summary`)),
  create: (projectId, body) => d(http.post(`${P(projectId)}/change-requests`, body)),
  get: (id) => d(http.get(`${V}/change-requests/${id}`)),
  update: (id, body) => d(http.patch(`${V}/change-requests/${id}`, body)),
  seeds: (id, body) => d(http.put(`${V}/change-requests/${id}/seeds`, body)),
  analyse: (id, rowVersion) => d(http.post(`${V}/change-requests/${id}/analyse`, { row_version: rowVersion })),
  decide: (id, body) => d(http.post(`${V}/change-requests/${id}/decide`, body)),
  correct: (id, body) => d(http.post(`${V}/change-requests/${id}/decision-correction`, body)),
  retire: (id, rowVersion) => del(`${V}/change-requests/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/change-requests/${id}/restore`)),
};

export const benefitApi = {
  list: (projectId, params = {}) => d(http.get(`${P(projectId)}/benefits`, { params })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/benefits`, body)),
  get: (id) => d(http.get(`${V}/benefits/${id}`)),
  update: (id, body) => d(http.patch(`${V}/benefits/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/benefits/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/benefits/${id}/restore`)),
  link: (id, solutionId, pct) => d(http.put(`${V}/benefits/${id}/solutions/${solutionId}`, { contribution_pct: pct })),
  unlink: (id, solutionId) => d(http.delete(`${V}/benefits/${id}/solutions/${solutionId}`)),
  ofSolution: (solutionId) => d(http.get(`${V}/solutions/${solutionId}/benefits`)),
  ranking: (projectId) => d(http.get(`${P(projectId)}/value-ranking`)),
  gap: (projectId) => d(http.get(`${P(projectId)}/benefit-gap`)),
};

export const riskApi = {
  list: (projectId, params = {}) => d(http.get(`${P(projectId)}/risks`, { params })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/risks`, body)),
  get: (id) => d(http.get(`${V}/risks/${id}`)),
  update: (id, body) => d(http.patch(`${V}/risks/${id}`, body)),
  materialise: (id, body) => d(http.post(`${V}/risks/${id}/materialise`, body)),
  retire: (id, rowVersion) => del(`${V}/risks/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/risks/${id}/restore`)),
};

export const phaseApi = {
  list: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/phases`, { params: { include_retired: includeRetired } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/phases`, body)),
  update: (id, body) => d(http.patch(`${V}/phases/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/phases/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/phases/${id}/restore`)),
  reorder: (projectId, order) => d(http.post(`${P(projectId)}/phases/reorder`, { order })),
  plan: (projectId) => d(http.get(`${P(projectId)}/phase-plan`)),
  split: (solutionId) => d(http.get(`${V}/solutions/${solutionId}/phase-split`)),
  saveSplit: (solutionId, body) => d(http.put(`${V}/solutions/${solutionId}/phase-split`, body)),
  deps: (solutionId) => d(http.get(`${V}/solutions/${solutionId}/dependencies`)),
  link: (solutionId, body) => d(http.post(`${V}/solutions/${solutionId}/dependencies`, body)),
  unlink: (solutionId, linkId, rowVersion) => del(`${V}/solutions/${solutionId}/dependencies/${linkId}`, rowVersion),
};

export const orgApi = {
  units: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/org-units`, { params: { include_retired: includeRetired } })),
  createUnit: (projectId, body) => d(http.post(`${P(projectId)}/org-units`, body)),
  updateUnit: (id, body) => d(http.patch(`${V}/org-units/${id}`, body)),
  retireUnit: (id, rowVersion) => del(`${V}/org-units/${id}`, rowVersion),
  restoreUnit: (id) => d(http.patch(`${V}/org-units/${id}/restore`)),
  roles: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/org-roles`, { params: { include_retired: includeRetired } })),
  createRole: (projectId, body) => d(http.post(`${P(projectId)}/org-roles`, body)),
  updateRole: (id, body) => d(http.patch(`${V}/org-roles/${id}`, body)),
  retireRole: (id, rowVersion) => del(`${V}/org-roles/${id}`, rowVersion),
  restoreRole: (id) => d(http.patch(`${V}/org-roles/${id}/restore`)),
};

export const chartApi = {
  counts: (projectId) => d(http.get(`${P(projectId)}/bfc-sets`)),
  copy: (projectId, toSet, fromSet, confirmHash = null) =>
    d(http.post(`${P(projectId)}/bfc-sets/${toSet}/copy-from/${fromSet}`, { confirm_hash: confirmHash })),
  completeness: (projectId, bfcSet = 'TO_BE') =>
    d(http.get(`${P(projectId)}/process-completeness`, { params: { bfc_set: bfcSet } })),
};

export const triggerApi = {
  list: (projectId, includeRetired = false) =>
    d(http.get(`${P(projectId)}/process-triggers`, { params: { include_retired: includeRetired } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/process-triggers`, body)),
  update: (id, body) => d(http.patch(`${V}/process-triggers/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/process-triggers/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/process-triggers/${id}/restore`)),
};

export const dfdRuleApi = {
  get: (projectId) => d(http.get(`${P(projectId)}/dfd-rule`)),
  preview: (projectId, body) => d(http.post(`${P(projectId)}/dfd-rule/preview`, body)),
  save: (projectId, body) => d(http.put(`${P(projectId)}/dfd-rule`, body)),
};

export const dfdApi = {
  graph: (nodeId) => d(http.get(`${V}/bfc-nodes/${nodeId}/dfd`)),
  mermaid: (nodeId, order = false) => d(http.get(`${V}/bfc-nodes/${nodeId}/dfd/export`,
    { params: { format: 'mermaid', order }, ...asText })),
  handOff: (fromNodeId, body) => d(http.post(`${V}/bfc-nodes/${fromNodeId}/hand-offs`, body)),
};

const L = (projectId, type, scopeKey) => `${P(projectId)}/diagram-layouts/${type}/${scopeKey}`;

export const layoutApi = {
  get: (projectId, type, scopeKey) => d(http.get(L(projectId, type, scopeKey))),
  save: (projectId, type, scopeKey, items) => d(http.put(L(projectId, type, scopeKey), items)),
  reset: (projectId, type, scopeKey) => d(http.delete(L(projectId, type, scopeKey))),
};

export const erdApi = {
  graph: (projectId, area) => d(http.get(`${P(projectId)}/erd`, { params: area ? { subject_area: area } : {} })),
  mermaid: (projectId, area) => d(http.get(`${P(projectId)}/erd/export`,
    { params: { format: 'mermaid', ...(area ? { subject_area: area } : {}) }, ...asText })),
};

export const XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

async function readBlobError(err) {
  const data = err?.response?.data;
  if (data instanceof Blob) {
    try { err.response.data = JSON.parse(await data.text()); } catch { /* not JSON: keep the fallback */ }
  }
  return err;
}

const dispositionName = (headers, fallback) =>
  /filename="([^"]+)"/.exec(String(headers?.['content-disposition'] ?? ''))?.[1] ?? fallback;

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

async function download(url, fallback) {
  try {
    const r = await http.get(url, { responseType: 'blob' });
    const name = dispositionName(r.headers, fallback);
    saveBlob(r.data, name);
    return name;
  } catch (err) {
    throw await readBlobError(err);
  }
}

export const flowFileApi = {
  export: (nodeId) => download(`${V}/bfc-nodes/${nodeId}/process-flow-json`, 'vb-flow.json'),
  promptPack: async () => {
    const s = await d(http.get(`${V}/process-flow-json/schema`));
    saveBlob(new Blob([s.prompt_pack], { type: 'text/markdown' }), 'vb-process-flow-2.0-prompt-pack.md');
  },
  schema: async () => {
    const s = await d(http.get(`${V}/process-flow-json/schema`));
    const body = JSON.stringify({ approved_ai_service: s.approved_ai_service, ai_rules: s.ai_rules,
      schema: s.schema, example: s.example }, null, 2);
    saveBlob(new Blob([body], { type: 'application/json' }), 'vb-process-flow-2.0-schema.json');
  },
};

export const importApi = {
  template: (projectId, target) => download(`${P(projectId)}/bulk/templates/${target}`, `vb-${target}-template.xlsx`),
  export: (projectId, target) => download(`${P(projectId)}/bulk/${target}/export`, `vb-${target}-export.xlsx`),
  validate: (projectId, target, buffer, fileName) => d(http.post(`${P(projectId)}/bulk/${target}/validate`, buffer,
    { headers: { 'Content-Type': XLSX_TYPE, 'X-VB-File-Name': encodeURIComponent(fileName) } })),
  check: (projectId, target, buffer, fileName) => d(http.post(`${P(projectId)}/bulk/${target}/check`, buffer,
    { headers: { 'Content-Type': XLSX_TYPE, 'X-VB-File-Name': encodeURIComponent(fileName) } })),
  batch: (batchId) => d(http.get(`${V}/bulk/batches/${batchId}`)),
  preview: (batchId) => d(http.get(`${V}/bulk/batches/${batchId}/preview`)),
  validateFlow: (projectId, anchorId, mode, buffer, fileName) => d(http.post(`${P(projectId)}/bulk/process-flow/validate`,
    buffer, { params: { anchor_bfc_node_id: anchorId, mode },
      headers: { 'Content-Type': 'application/json', 'X-VB-File-Name': encodeURIComponent(fileName) } })),
  commit: (batchId, { row_version, acknowledged_inserts, acknowledged_updates = null, acknowledged_retires = null }) =>
    d(http.post(`${V}/bulk/batches/${batchId}/commit`,
      { row_version, acknowledged_inserts, acknowledged_updates, acknowledged_retires })),
};

export const appApi = {
  list: (projectId, includeRetired = false) => d(http.get(`${P(projectId)}/applications`, { params: { include_retired: includeRetired } })),
  create: (projectId, body) => d(http.post(`${P(projectId)}/applications`, body)),
  get: (id) => d(http.get(`${V}/applications/${id}`)),
  update: (id, body) => d(http.patch(`${V}/applications/${id}`, body)),
  retire: (id, rowVersion) => del(`${V}/applications/${id}`, rowVersion),
  restore: (id) => d(http.patch(`${V}/applications/${id}/restore`)),
  solutions: (id) => d(http.get(`${V}/applications/${id}/solutions`)),
  steps: (id) => d(http.get(`${V}/applications/${id}/bfc-nodes`)),
  brs: (id) => d(http.get(`${V}/applications/${id}/business-requirements`)),
  frs: (id) => d(http.get(`${V}/applications/${id}/function-requirements`)),
};

export const ifaceApi = {
  get: (frId) => d(http.get(`${V}/function-requirements/${frId}/interface`)),
  put: (frId, body) => d(http.put(`${V}/function-requirements/${frId}/interface`, body)),
  remove: (frId, rowVersion) => del(`${V}/function-requirements/${frId}/interface`, rowVersion),
  list: (projectId, params = {}) => d(http.get(`${P(projectId)}/interfaces`, { params })),
  export: (projectId, params = {}) =>
    download(`${P(projectId)}/interfaces/export?${new URLSearchParams(params)}`, 'vb-interfaces.xlsx'),
};

export const effortApi = {
  card: (projectId) => d(http.get(`${P(projectId)}/rate-card`)),
  saveCard: (projectId, body) => d(http.put(`${P(projectId)}/rate-card`, body)),
  rate: (frId, body) => d(http.patch(`${V}/function-requirements/${frId}/complexity`, body)),
  summary: (projectId) => d(http.get(`${P(projectId)}/effort-summary`)),
};

export const volumeApi = {
  setBasis: (projectId, body) => d(http.put(`${P(projectId)}/fte-basis`, body)),
  summary: (projectId) => d(http.get(`${P(projectId)}/volume-summary`)),
};

export const scopeSummaryApi = {
  get: (projectId) => d(http.get(`${P(projectId)}/scope-summary`)),
};

export const baselineApi = {
  list: (projectId) => d(http.get(`${P(projectId)}/baselines`)),
  archive: (baselineId) => d(http.get(`/api/v1/baselines/${baselineId}/archive`)),
  next: (projectId, bump) => d(http.get(`${P(projectId)}/baselines/next`, { params: { bump } })),
  freeze: (projectId, body) => d(http.post(`${P(projectId)}/baselines/freeze`, body)),
  diff: (projectId, from, to, priced) =>
    d(http.get(`${P(projectId)}/baselines/diff`, { params: { from, to, priced } })),
  get: (id) => d(http.get(`${V}/baselines/${id}`)),
  rows: (id, entity, offset, limit) => d(http.get(`${V}/baselines/${id}/rows/${entity}`, { params: { offset, limit } })),
  approve: (id, body) => d(http.post(`${V}/baselines/${id}/approve`, body)),
};

export const codeListApi = {
  project: (projectId) => d(http.get(`${P(projectId)}/code-lists`)),
  addProject: (projectId, category, body) => d(http.post(`${P(projectId)}/code-lists/${category}`, body)),
  hide: (projectId, codeId) => d(http.post(`${P(projectId)}/code-lists/hidden`, { code_id: codeId })),
  unhide: (projectId, codeId) => d(http.delete(`${P(projectId)}/code-lists/hidden`, { params: { code_id: codeId } })),
  company: () => d(http.get(`${V}/code-lists`)),
  addCompany: (category, body) => d(http.post(`${V}/code-lists/${category}`, body)),
  update: (codeId, body) => d(http.patch(`${V}/code-master/${codeId}`, body)),
  retire: (codeId, rowVersion) => del(`${V}/code-master/${codeId}`, rowVersion),
  restore: (codeId, rowVersion) => d(http.patch(`${V}/code-master/${codeId}/restore`, { row_version: rowVersion })),
};
