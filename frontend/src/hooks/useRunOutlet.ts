import { useOutletContext } from 'react-router-dom';
import type { PipelineEvent, RunDetail } from '../types';

export interface RunOutletContext {
  run: RunDetail;
  events: PipelineEvent[];
  connected: boolean;
  reloadRun: (silent?: boolean) => Promise<void>;
}

export function useRunOutlet(): RunOutletContext {
  return useOutletContext<RunOutletContext>();
}
