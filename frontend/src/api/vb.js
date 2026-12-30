// One module per resource would come with the slices; the foundation is small enough for one.
import { http } from './client';

const d = (p) => p.then((r) => r.data);

export const api = {
  setupStatus: () => d(http.get('/auth/setup')),
  setup: (body) => d(http.post('/auth/setup', body)),
  login: (body) => d(http.post('/auth/login', body)),
  me: () => d(http.get('/auth/me')),
  // G1; `token`: a session not stored yet (the reset screen)
  changePassword: (body, token) => d(http.post('/auth/password', body, token && { headers: { Authorization: `Bearer ${token}` } })),
  resetPassword: (id) => d(http.post(`/api/v1/users/${id}/password-reset`)),               // G1: never an admin

  users: () => d(http.get('/api/v1/users')),
  createUser: (body) => d(http.post('/api/v1/users', body)),
  deactivateUser: (id) => d(http.patch(`/api/v1/users/${id}/deactivate`)),
  setPlatformAdmin: (id, body) => d(http.patch(`/api/v1/users/${id}/platform-admin`, body)),   // removal only (slice 17)
  // slice 17: admin rights are a request a second, independent admin decides
  grantRequests: () => d(http.get('/api/v1/admin/grant-requests')),
  requestGrant: (userId, body) => d(http.post(`/api/v1/users/${userId}/grant-requests`, body)),
  approveGrant: (id, body) => d(http.post(`/api/v1/grant-requests/${id}/approve`, body)),
  rejectGrant: (id, body) => d(http.post(`/api/v1/grant-requests/${id}/reject`, body)),
  cancelGrant: (id, body) => d(http.post(`/api/v1/grant-requests/${id}/cancel`, body)),
  setUserKind: (id, body) => d(http.patch(`/api/v1/users/${id}/kind`, body)),
  accessChangePreview: (id, body) => d(http.post(`/api/v1/users/${id}/access-change-preview`, body)),
  clients: () => d(http.get('/api/v1/clients')),
  createClient: (body) => d(http.post('/api/v1/clients', body)),

  // slice 16: removal requests (execution is the operator's job, never a route)
  purgeRequests: () => d(http.get('/api/v1/purge-requests')),
  archiveOverview: () => d(http.get('/api/v1/admin/archive-overview')),
  weeklyCheck: () => d(http.get('/api/v1/admin/weekly-check')),
  requestPurge: (projectId, body) => d(http.post(`/api/v1/projects/${projectId}/purge-requests`, body)),
  requestArchiveDeletion: (archiveId, body) => d(http.post(`/api/v1/purge-requests/${archiveId}/delete-archive`, body)),
  approvePurge: (id, body) => d(http.post(`/api/v1/purge-requests/${id}/approve`, body)),
  cancelPurge: (id, body) => d(http.post(`/api/v1/purge-requests/${id}/cancel`, body)),
  projects: () => d(http.get('/api/v1/projects')),
  project: (id) => d(http.get(`/api/v1/projects/${id}`)),
  createProject: (body) => d(http.post('/api/v1/projects', body)),
  updateProject: (id, body) => d(http.patch(`/api/v1/projects/${id}`, body)),
  // slice 16: status and its archive clock; reopen and retire are a platform admin's
  setProjectStatus: (id, body) => d(http.patch(`/api/v1/projects/${id}/status`, body)),
  reopenProject: (id, body) => d(http.post(`/api/v1/projects/${id}/reopen`, body)),
  retireProject: (id, body) => d(http.post(`/api/v1/projects/${id}/retire`, body)),
  projectTemplates: () => d(http.get('/api/v1/project-templates')),
  componentCatalogue: () => d(http.get('/api/v1/project-components')),
  components: (id) => d(http.get(`/api/v1/projects/${id}/components`)),
  setComponents: (id, body) => d(http.put(`/api/v1/projects/${id}/components`, body)),
  setDepth: (id, body) => d(http.put(`/api/v1/projects/${id}/data-model-depth`, body)),
  codes: (projectId, category) => d(http.get(`/api/v1/projects/${projectId}/code-master/${category}`)),

  access: (projectId) => d(http.get(`/api/v1/projects/${projectId}/access`)),
  members: (projectId) => d(http.get(`/api/v1/projects/${projectId}/members`)),
  memberCandidates: (projectId) => d(http.get(`/api/v1/projects/${projectId}/member-candidates`)),
  addMember: (projectId, body) => d(http.post(`/api/v1/projects/${projectId}/members`, body)),
  changeMember: (id, body) => d(http.patch(`/api/v1/project-members/${id}`, body)),
  removeMember: (id, rowVersion) => d(http.delete(`/api/v1/project-members/${id}`, { params: { row_version: rowVersion } })),
  setRestriction: (projectId, body) => d(http.put(`/api/v1/projects/${projectId}/restriction`, body)),

  programs: () => d(http.get('/api/v1/programs')),
  program: (id) => d(http.get(`/api/v1/programs/${id}`)),
  programMembers: (id) => d(http.get(`/api/v1/programs/${id}/members`)),
  programMemberCandidates: (id) => d(http.get(`/api/v1/programs/${id}/member-candidates`)),
  addProgramMember: (id, body) => d(http.post(`/api/v1/programs/${id}/members`, body)),
  changeProgramMember: (id, body) => d(http.patch(`/api/v1/program-members/${id}`, body)),
  removeProgramMember: (id, rowVersion) => d(http.delete(`/api/v1/program-members/${id}`, { params: { row_version: rowVersion } })),
  programProjects: (id) => d(http.get(`/api/v1/programs/${id}/projects`)),
  createProgram: (body) => d(http.post('/api/v1/programs', body)),
  updateProgram: (id, body) => d(http.patch(`/api/v1/programs/${id}`, body)),      // slice 1f §3.7
  moveIntoProgram: (id, body) => d(http.post(`/api/v1/programs/${id}/projects`, body)),
};
