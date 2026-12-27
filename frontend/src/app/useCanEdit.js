import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/vb';
import { useAuth } from './AuthContext';
import { keys } from './links';

// The server's level ranks (services/access.LEVEL_RANK, D-71): PLATFORM is a platform admin.
const RANK = { VIEW: 1, EDIT: 2, ADMIN: 3, PLATFORM: 4 };

function useLevelAtLeast(min) {
  const { projectId } = useParams();
  const { isAdmin } = useAuth();
  const q = useQuery({ queryKey: keys.project(projectId), queryFn: () => api.project(projectId),
    enabled: Boolean(projectId) });
  if (!projectId) return isAdmin;
  return (RANK[q.data?.my_access_level] ?? 0) >= RANK[min];
}

export function useCanEdit() {
  return useLevelAtLeast('EDIT');
}

export function useCanAdmin() {
  return useLevelAtLeast('ADMIN');
}
