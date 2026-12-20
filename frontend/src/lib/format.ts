import type { AgentStatus, ClaimStatus, RunStatus } from '../types';

export function formatNumber(value: number): string {
  return new Intl.NumberFormat('en-US').format(value);
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(date);
}

export function formatShortDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric' }).format(date);
}

export function timeAgo(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (seconds < 60) return 'just now';
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return formatShortDate(value);
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '';
  if (ms < 1000) return `${ms} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)}s`;
  const minutes = Math.floor(seconds / 60);
  const rem = Math.round(seconds % 60);
  return `${minutes}m ${rem}s`;
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}

export interface StatusMeta {
  label: string;
  badge: string;
  dot: string;
  text: string;
}

export const RUN_STATUS_META: Record<RunStatus, StatusMeta> = {
  queued: {
    label: 'Queued',
    badge: 'bg-slate-500/10 text-slate-300 ring-slate-400/20',
    dot: 'bg-slate-400',
    text: 'text-slate-300',
  },
  running: {
    label: 'Running',
    badge: 'bg-sky-500/10 text-sky-300 ring-sky-400/25',
    dot: 'bg-sky-400',
    text: 'text-sky-300',
  },
  awaiting_approval: {
    label: 'Awaiting approval',
    badge: 'bg-amber-500/10 text-amber-300 ring-amber-400/25',
    dot: 'bg-amber-400',
    text: 'text-amber-300',
  },
  approved: {
    label: 'Approved',
    badge: 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/25',
    dot: 'bg-emerald-400',
    text: 'text-emerald-300',
  },
  failed: {
    label: 'Failed',
    badge: 'bg-rose-500/10 text-rose-300 ring-rose-400/25',
    dot: 'bg-rose-400',
    text: 'text-rose-300',
  },
};

export const AGENT_STATUS_META: Record<AgentStatus, StatusMeta> = {
  waiting: {
    label: 'Waiting',
    badge: 'bg-slate-500/10 text-slate-400 ring-slate-500/20',
    dot: 'bg-slate-500',
    text: 'text-slate-400',
  },
  running: {
    label: 'Running',
    badge: 'bg-sky-500/10 text-sky-300 ring-sky-400/25',
    dot: 'bg-sky-400',
    text: 'text-sky-300',
  },
  completed: {
    label: 'Completed',
    badge: 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/25',
    dot: 'bg-emerald-400',
    text: 'text-emerald-300',
  },
  failed: {
    label: 'Failed',
    badge: 'bg-rose-500/10 text-rose-300 ring-rose-400/25',
    dot: 'bg-rose-400',
    text: 'text-rose-300',
  },
  needs_revision: {
    label: 'Needs revision',
    badge: 'bg-amber-500/10 text-amber-300 ring-amber-400/25',
    dot: 'bg-amber-400',
    text: 'text-amber-300',
  },
  awaiting_approval: {
    label: 'Awaiting your review',
    badge: 'bg-violet-500/10 text-violet-300 ring-violet-400/25',
    dot: 'bg-violet-400',
    text: 'text-violet-300',
  },
};

export const FACT_CHECK_STATUS_META: Record<string, StatusMeta> = {
  verified: {
    label: 'Verified',
    badge: 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/25',
    dot: 'bg-emerald-400',
    text: 'text-emerald-300',
  },
  verified_with_caveats: {
    label: 'Verified with caveats',
    badge: 'bg-sky-500/10 text-sky-300 ring-sky-400/25',
    dot: 'bg-sky-400',
    text: 'text-sky-300',
  },
  requires_revision: {
    label: 'Revision required',
    badge: 'bg-amber-500/10 text-amber-300 ring-amber-400/25',
    dot: 'bg-amber-400',
    text: 'text-amber-300',
  },
};

export function factCheckStatusMeta(status: string | null | undefined): StatusMeta {
  if (status && FACT_CHECK_STATUS_META[status]) return FACT_CHECK_STATUS_META[status];
  return {
    label: status ? status.replace(/_/g, ' ') : 'Not checked',
    badge: 'bg-slate-500/10 text-slate-300 ring-slate-500/20',
    dot: 'bg-slate-500',
    text: 'text-slate-300',
  };
}

export const CLAIM_STATUS_META: Record<ClaimStatus, { label: string; badge: string; bar: string; icon: string }> = {
  VERIFIED: {
    label: 'Verified',
    badge: 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/25',
    bar: 'bg-emerald-400',
    icon: 'text-emerald-400',
  },
  PARTIALLY_SUPPORTED: {
    label: 'Partially supported',
    badge: 'bg-sky-500/10 text-sky-300 ring-sky-400/25',
    bar: 'bg-sky-400',
    icon: 'text-sky-400',
  },
  UNSUPPORTED: {
    label: 'Unsupported',
    badge: 'bg-amber-500/10 text-amber-300 ring-amber-400/25',
    bar: 'bg-amber-400',
    icon: 'text-amber-400',
  },
  CONTRADICTED: {
    label: 'Contradicted',
    badge: 'bg-rose-500/10 text-rose-300 ring-rose-400/25',
    bar: 'bg-rose-400',
    icon: 'text-rose-400',
  },
};

export const SOURCE_TYPE_LABELS: Record<string, string> = {
  official_docs: 'Official documentation',
  academic: 'Academic paper',
  engineering_blog: 'Engineering blog',
  tech_publication: 'Technology publication',
  community: 'Community discussion',
  reference: 'Reference',
  other: 'Other source',
};

export const SOURCE_TYPE_STYLES: Record<string, string> = {
  official_docs: 'bg-indigo-500/10 text-indigo-300 ring-indigo-400/25',
  academic: 'bg-violet-500/10 text-violet-300 ring-violet-400/25',
  engineering_blog: 'bg-cyan-500/10 text-cyan-300 ring-cyan-400/25',
  tech_publication: 'bg-sky-500/10 text-sky-300 ring-sky-400/25',
  community: 'bg-amber-500/10 text-amber-300 ring-amber-400/25',
  reference: 'bg-slate-500/10 text-slate-300 ring-slate-400/20',
  other: 'bg-slate-500/10 text-slate-300 ring-slate-400/20',
};

export const FINDING_TYPE_STYLES: Record<string, string> = {
  fact: 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/20',
  opinion: 'bg-amber-500/10 text-amber-300 ring-amber-400/20',
  benchmark: 'bg-sky-500/10 text-sky-300 ring-sky-400/20',
  argument: 'bg-violet-500/10 text-violet-300 ring-violet-400/20',
  limitation: 'bg-rose-500/10 text-rose-300 ring-rose-400/20',
};

export const AGENT_ICON_NAMES: Record<string, string> = {
  researcher: 'search',
  critical_analysis: 'scale',
  outliner: 'list',
  writer: 'pen',
  fact_checker: 'shield',
  editor: 'sparkles',
  seo_agent: 'megaphone',
  human_approval: 'usercheck',
};

export const STAGE_LABELS: Record<string, string> = {
  queued: 'Queued',
  researcher: 'Researching sources',
  critical_analysis: 'Critical analysis',
  outliner: 'Outlining',
  writer: 'Writing draft',
  fact_checker: 'Fact-checking',
  editor: 'Editing',
  seo_agent: 'Generating SEO metadata',
  human_approval: 'Awaiting human approval',
  completed: 'Completed',
  failed: 'Failed',
};

export function stageLabel(stage: string): string {
  return STAGE_LABELS[stage] ?? stage.replace(/_/g, ' ');
}

export function revisionReasonLabel(reason: string): string {
  switch (reason) {
    case 'initial':
      return 'Initial draft';
    case 'fact_check':
      return 'Fact-check revision';
    case 'human_feedback':
      return 'Human reviewer feedback';
    default:
      return reason.replace(/_/g, ' ');
  }
}

export function credibilityLabel(level: string): string {
  if (level === 'high') return 'High credibility';
  if (level === 'medium') return 'Medium credibility';
  return 'Low credibility';
}

export function credibilityBadge(level: string): string {
  if (level === 'high') return 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/25';
  if (level === 'medium') return 'bg-sky-500/10 text-sky-300 ring-sky-400/25';
  return 'bg-amber-500/10 text-amber-300 ring-amber-400/25';
}

export function truncate(text: string, max = 140): string {
  if (!text) return '';
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}
