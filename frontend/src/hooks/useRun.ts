import { useCallback, useEffect, useState } from 'react';
import { api, errorMessage } from '../services/api';
import type { RunDetail } from '../types';

export function useRun(runId: string | undefined) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async (silent = false) => {
    if (!runId) return;
    if (!silent) setLoading(true);
    try {
      const data = await api.getRun(runId);
      setRun(data);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      if (!silent) setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    setRun(null);
    void reload();
  }, [reload]);

  return { run, loading, error, reload, setRun };
}
