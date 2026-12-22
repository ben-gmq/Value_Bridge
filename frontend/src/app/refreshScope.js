import { keys } from './links';

// The figures read through solutions, FRs and their links: the home page, the effort page and every data flow diagram
// (SB-12, SB-13). Any save that rates or tags an FR, links or rejects a solution, or allocates a system calls this.
export function refreshScope(qc, projectId) {
  for (const key of [keys.scopeSummary, keys.effortSummary, keys.flows]) qc.invalidateQueries({ queryKey: key(projectId) });
}
