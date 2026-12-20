import type { AgentStatus, RunStatus } from '../types';
import {
  AGENT_STATUS_META,
  factCheckStatusMeta,
  RUN_STATUS_META,
} from '../lib/format';

export function Pill({
  children,
  className = '',
  title,
}: {
  children: React.ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide ring-1 ring-inset ${className}`}
    >
      {children}
    </span>
  );
}

export function RunStatusBadge({ status, className = '' }: { status: RunStatus; className?: string }) {
  const meta = RUN_STATUS_META[status] ?? RUN_STATUS_META.queued;
  const pulse = status === 'running' || status === 'queued';
  return (
    <Pill className={`${meta.badge} ${className}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot} ${pulse ? 'animate-pulse' : ''}`} />
      {meta.label}
    </Pill>
  );
}

export function AgentStatusBadge({ status }: { status: AgentStatus }) {
  const meta = AGENT_STATUS_META[status] ?? AGENT_STATUS_META.waiting;
  const pulse = status === 'running';
  return (
    <Pill className={meta.badge}>
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot} ${pulse ? 'animate-pulse' : ''}`} />
      {meta.label}
    </Pill>
  );
}

export function FactCheckStatusBadge({
  status,
  approved,
}: {
  status: string | null | undefined;
  approved?: boolean | null;
}) {
  const meta = factCheckStatusMeta(status);
  const effective =
    approved === false && status === 'verified'
      ? factCheckStatusMeta('requires_revision')
      : meta;
  return (
    <Pill className={effective.badge}>
      <span className={`h-1.5 w-1.5 rounded-full ${effective.dot}`} />
      {effective.label}
    </Pill>
  );
}

export function DemoBadge({ label = 'Demo data' }: { label?: string }) {
  return (
    <Pill className="bg-fuchsia-500/10 text-fuchsia-300 ring-fuchsia-400/25" title="Fixture-backed demonstration run; not a live DeepSeek execution">
      <span className="h-1.5 w-1.5 rounded-full bg-fuchsia-400" />
      {label}
    </Pill>
  );
}
