import { useEffect, useRef, useState } from 'react';
import { api } from '../services/api';
import type { PipelineEvent } from '../types';

const TERMINAL_EVENTS = new Set(['run_completed', 'run_failed']);

/**
 * Subscribes to the real backend SSE stream for a run. Events are persisted server-side,
 * so reconnects replay anything missed via the browser's Last-Event-ID support.
 */
export function useRunEvents(runId: string | undefined) {
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [streamError, setStreamError] = useState(false);
  const seenIds = useRef<Set<number>>(new Set());
  const sourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!runId) return;
    seenIds.current = new Set();
    setEvents([]);
    setConnected(false);
    setStreamError(false);
    let closedByUs = false;

    const source = new EventSource(api.eventsUrl(runId));
    sourceRef.current = source;

    source.onopen = () => {
      setConnected(true);
      setStreamError(false);
    };

    source.onmessage = (message) => {
      try {
        const event = JSON.parse(message.data) as PipelineEvent;
        if (typeof event.id !== 'number' || seenIds.current.has(event.id)) return;
        seenIds.current.add(event.id);
        setEvents((prev) => {
          if (prev.some((e) => e.id === event.id)) return prev;
          return [...prev, event].sort((a, b) => a.id - b.id);
        });
        if (TERMINAL_EVENTS.has(event.type)) {
          closedByUs = true;
          source.close();
          setConnected(false);
        }
      } catch {
        // ignore malformed event frames
      }
    };

    source.onerror = () => {
      if (closedByUs) return;
      setConnected(false);
      setStreamError(true);
      // EventSource reconnects automatically; if the server ended a completed stream, close it.
      if (source.readyState === EventSource.CLOSED) {
        source.close();
      }
    };

    return () => {
      closedByUs = true;
      source.close();
      sourceRef.current = null;
    };
  }, [runId]);

  return { events, connected, streamError };
}
