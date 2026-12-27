import { useCallback, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/vb';

export function useCodes(projectId, category) {
  const q = useQuery({ queryKey: ['codes', String(projectId), category],
    queryFn: () => api.codes(projectId, category), enabled: Boolean(projectId), staleTime: 300_000 });
  const codes = useMemo(() => q.data ?? [], [q.data]);
  const getLabel = useCallback((code) => codes.find((c) => c.code === code)?.label ?? code, [codes]);
  const options = useCallback((current) => codes.filter((c) => !c.is_hidden || c.code === current), [codes]);
  return { codes, options, getLabel, loading: q.isLoading };
}
