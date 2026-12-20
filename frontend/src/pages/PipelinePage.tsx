import { useEffect, useMemo, useRef } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CircleDot,
  Clock,
  FileText,
  Flag,
  Loader2,
  PencilLine,
  Repeat2,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
  XCircle,
  Zap,
} from 'lucide-react';
import { useRunOutlet } from '../hooks/useRunOutlet';
import type { AgentInfo, PipelineEvent } from '../types';
import { AgentIcon } from '../components/AgentIcon';
import { AgentStatusBadge, FactCheckStatusBadge } from '../components/StatusBadge';
import {
  AGENT_STATUS_META,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatTime,
  revisionReasonLabel,
  shortId,
  truncate,
} from '../lib/format';

const STATUS_RING: Record<string, string> = {
  waiting: 'border-white/10 bg-white/[0.03] text-slate-500',
  running: 'border-sky-400/40 bg-sky-500/15 text-sky-300 shadow-[0_0_0_4px_rgba(56,189,248,.08)]',
  completed: 'border-emerald-400/30 bg-emerald-500/10 text-emerald-300',
  failed: 'border-rose-400/35 bg-rose-500/10 text-rose-300',
  needs_revision: 'border-amber-400/35 bg-amber-500/10 text-amber-300',
  awaiting_approval: 'border-violet-400/35 bg-violet-500/12 text-violet-300',
};

const AGENT_TONE: Record<string, string> = {
  researcher: 'from-sky-500/20 to-blue-500/5',
  critical_analysis: 'from-violet-500/20 to-fuchsia-500/5',
  outliner: 'from-indigo-500/20 to-blue-500/5',
  writer: 'from-cyan-500/20 to-sky-500/5',
  fact_checker: 'from-amber-500/20 to-orange-500/5',
  editor: 'from-fuchsia-500/20 to-violet-500/5',
  seo_agent: 'from-emerald-500/20 to-teal-500/5',
  human_approval: 'from-violet-500/20 to-indigo-500/5',
};

function eventVisual(type: string): { Icon: typeof Zap; tone: string } {
  switch (type) {
    case 'run_started':
      return { Icon: Sparkles, tone: 'text-indigo-300 bg-indigo-500/10 ring-indigo-400/20' };
    case 'run_resumed':
      return { Icon: RotateCcw, tone: 'text-sky-300 bg-sky-500/10 ring-sky-400/20' };
    case 'agent_started':
      return { Icon: Loader2, tone: 'text-sky-300 bg-sky-500/10 ring-sky-400/20' };
    case 'agent_progress':
      return { Icon: Zap, tone: 'text-slate-300 bg-white/[0.05] ring-white/10' };
    case 'agent_completed':
      return { Icon: CheckCircle2, tone: 'text-emerald-300 bg-emerald-500/10 ring-emerald-400/20' };
    case 'agent_failed':
    case 'run_failed':
      return { Icon: XCircle, tone: 'text-rose-300 bg-rose-500/10 ring-rose-400/20' };
    case 'revision_requested':
      return { Icon: Repeat2, tone: 'text-amber-300 bg-amber-500/10 ring-amber-400/25' };
    case 'max_revisions_reached':
      return { Icon: ShieldAlert, tone: 'text-orange-300 bg-orange-500/10 ring-orange-400/25' };
    case 'fact_check_completed':
      return { Icon: ShieldCheck, tone: 'text-emerald-300 bg-emerald-500/10 ring-emerald-400/20' };
    case 'approval_required':
    case 'run_awaiting_approval':
      return { Icon: UserCheck, tone: 'text-violet-300 bg-violet-500/10 ring-violet-400/25' };
    case 'approval_recorded':
      return { Icon: Flag, tone: 'text-violet-300 bg-violet-500/10 ring-violet-400/25' };
    case 'article_edited':
      return { Icon: PencilLine, tone: 'text-sky-300 bg-sky-500/10 ring-sky-400/20' };
    case 'run_completed':
      return { Icon: CheckCircle2, tone: 'text-emerald-300 bg-emerald-500/10 ring-emerald-400/20' };
    default:
      return { Icon: CircleDot, tone: 'text-slate-400 bg-white/[0.04] ring-white/10' };
  }
}

function EventRow({ event }: { event: PipelineEvent }) {
  const { Icon, tone } = eventVisual(event.type);
  const highlight =
    event.type === 'revision_requested'
      ? 'border-amber-400/20 bg-amber-500/[0.05]'
      : event.type === 'max_revisions_reached'
        ? 'border-orange-400/25 bg-orange-500/[0.06]'
        : event.type === 'run_failed' || event.type === 'agent_failed'
          ? 'border-rose-400/20 bg-rose-500/[0.05]'
          : event.type === 'approval_required' || event.type === 'run_completed' || event.type === 'approval_recorded'
            ? 'border-violet-400/20 bg-violet-500/[0.05]'
            : 'border-transparent';
  return (
    <li className={`flex gap-2.5 rounded-xl border px-2.5 py-2 ${highlight}`}>
      <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg ring-1 ring-inset ${tone}`}>
        <Icon className="h-3.5 w-3.5" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-[12.5px] leading-snug text-slate-200">{event.message}</p>
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10.5px] text-slate-500">
          <span className="font-mono">{formatTime(event.created_at)}</span>
          {event.agent ? <span className="uppercase tracking-wide">{event.agent.replace(/_/g, ' ')}</span> : null}
          <span className="font-mono text-slate-600">#{event.id}</span>
        </div>
      </div>
    </li>
  );
}

function DetailChips({ agent }: { agent: AgentInfo }) {
  const d = agent.details as Record<string, any>;
  const chips: React.ReactNode[] = [];
  if (agent.name === 'researcher' && d.sources_count !== undefined) {
    chips.push(<span key="s" className="chip">{d.sources_count} sources</span>);
    chips.push(<span key="f" className="chip">{d.findings_count} findings</span>);
    chips.push(<span key="q" className="chip">{d.valid_quotes} verified quotes</span>);
  } else if (agent.name === 'writer' && d.draft_version !== undefined) {
    chips.push(<span key="v" className="chip">draft v{d.draft_version}</span>);
    chips.push(<span key="w" className="chip">{formatNumber(Number(d.word_count ?? 0))} words</span>);
    if (d.revision_reason) {
      chips.push(<span key="r" className="chip">{revisionReasonLabel(String(d.revision_reason))}</span>);
    }
  } else if (agent.name === 'fact_checker' && d.total_claims !== undefined) {
    chips.push(
      <span key="v" className="chip border-emerald-400/20 text-emerald-300">{d.verified} verified</span>,
      <span key="p" className="chip border-sky-400/20 text-sky-300">{d.partially_supported} partial</span>,
      <span key="u" className="chip border-amber-400/20 text-amber-300">{d.unsupported} unsupported</span>,
      <span key="c" className="chip border-rose-400/20 text-rose-300">{d.contradicted} contradicted</span>,
    );
  } else if (agent.name === 'editor' && d.word_count !== undefined) {
    chips.push(<span key="w" className="chip">{formatNumber(Number(d.word_count))} words</span>);
    chips.push(
      <span key="c" className={`chip ${d.citations_preserved ? 'border-emerald-400/20 text-emerald-300' : 'border-amber-400/20 text-amber-300'}`}>
        {d.citations_preserved ? 'Citations preserved' : 'Citation safety fallback'}
      </span>,
    );
  } else if (agent.name === 'seo_agent' && d.slug) {
    chips.push(<span key="slug" className="chip font-mono">/{String(d.slug)}</span>);
  } else if (agent.name === 'critical_analysis' && d.positions) {
    chips.push(<span key="pos" className="chip">{(d.positions as string[]).length} positions</span>);
    chips.push(<span key="conf" className="chip">{d.conflicts} conflicts</span>);
    chips.push(<span key="ev" className="chip">evidence: {String(d.evidence_quality)}</span>);
  } else if (agent.name === 'outliner' && Array.isArray(d.sections)) {
    chips.push(<span key="sec" className="chip">{(d.sections as string[]).length} sections</span>);
    if (d.technical_complexity) chips.push(<span key="cx" className="chip">{String(d.technical_complexity)}</span>);
  }
  if (!chips.length) return null;
  return <div className="mt-3 flex flex-wrap gap-1.5">{chips}</div>;
}

function AgentCard({ agent, index, runId, awaiting }: { agent: AgentInfo; index: number; runId: string; awaiting: boolean }) {
  const meta = AGENT_STATUS_META[agent.status] ?? AGENT_STATUS_META.waiting;
  const latestAttempt = agent.attempts > 0 ? agent.attempts : null;
  return (
    <li className="relative flex gap-3 sm:gap-4">
      <div className="flex flex-col items-center">
        <span
          className={`relative z-10 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${STATUS_RING[agent.status] ?? STATUS_RING.waiting}`}
        >
          {agent.status === 'running' ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : agent.status === 'failed' ? (
            <XCircle className="h-4 w-4" />
          ) : (
            <AgentIcon name={agent.name} className="h-4 w-4" />
          )}
          {agent.status === 'completed' ? (
            <span className="absolute -bottom-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full border border-ink-900 bg-emerald-500 text-ink-950">
              <CheckCircle2 className="h-2.5 w-2.5" />
            </span>
          ) : null}
        </span>
        {index < 7 ? <span className="mt-1 w-px flex-1 bg-gradient-to-b from-white/12 to-white/[0.04]" /> : null}
      </div>

      <div
        className={`mb-3 min-w-0 flex-1 rounded-2xl border bg-ink-850/70 p-4 transition sm:p-5 ${
          agent.status === 'running'
            ? 'border-sky-400/25 shadow-[0_0_40px_-24px_rgba(56,189,248,.55)]'
            : agent.status === 'failed'
              ? 'border-rose-400/25'
              : agent.status === 'needs_revision'
                ? 'border-amber-400/20'
                : agent.status === 'awaiting_approval'
                  ? 'border-violet-400/25'
                  : 'border-white/[0.06]'
        } ${agent.status === 'waiting' ? 'opacity-75' : ''}`}
      >
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-[15px] font-semibold text-white">{agent.label}</h3>
              <span className="font-mono text-[10.5px] text-slate-600">0{index + 1}</span>
              {agent.attempts > 1 ? (
                <span className="rounded-md bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-300 ring-1 ring-inset ring-amber-400/20">
                  {agent.attempts} attempts
                </span>
              ) : null}
            </div>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">{agent.description}</p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            {agent.duration_ms !== null && agent.status !== 'running' && agent.status !== 'waiting' ? (
              <span className="inline-flex items-center gap-1 font-mono text-[11px] text-slate-500">
                <Clock className="h-3 w-3" /> {formatDuration(agent.duration_ms)}
              </span>
            ) : null}
            <AgentStatusBadge status={agent.status} />
          </div>
        </div>

        {agent.status === 'failed' && agent.error ? (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-rose-400/25 bg-rose-500/[0.08] p-3 text-[13px] leading-relaxed text-rose-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
            <span className="break-words">{agent.error}</span>
          </div>
        ) : agent.summary ? (
          <p
            className={`mt-3 text-[13px] leading-relaxed ${
              agent.status === 'running'
                ? 'text-sky-100/90'
                : agent.status === 'needs_revision'
                  ? 'text-amber-100/90'
                  : agent.status === 'awaiting_approval'
                    ? 'text-violet-100/90'
                    : 'text-slate-300'
            }`}
          >
            {agent.summary}
          </p>
        ) : (
          <p className="mt-3 text-[13px] italic text-slate-600">
            {agent.status === 'waiting' ? 'Waiting for upstream stages to finish.' : 'No output summary recorded.'}
          </p>
        )}

        {agent.status !== 'waiting' ? <DetailChips agent={agent} /> : null}

        {agent.status === 'running' ? (
          <div className="mt-3 h-1 overflow-hidden rounded-full bg-white/[0.05]">
            <div className="h-full w-1/2 animate-shimmer rounded-full bg-gradient-to-r from-transparent via-sky-400 to-transparent" />
          </div>
        ) : null}

        {agent.name === 'human_approval' && (agent.status === 'awaiting_approval' || awaiting) ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-violet-400/20 bg-violet-500/[0.07] px-3 py-2.5">
            <p className="text-xs text-violet-100/85">
              LangGraph is paused at <code className="font-mono text-[11px] text-violet-200">interrupt()</code> — no
              article is finalized until a human decides.
            </p>
            <Link to={`/runs/${runId}/approval`} className="btn-primary px-3 py-1.5 text-xs">
              Review &amp; Approve <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        ) : null}
      </div>
    </li>
  );
}

function RevisionLoopPanel({ run }: { run: ReturnType<typeof useRunOutlet>['run'] }) {
  const writer = run.agents.find((a) => a.name === 'writer');
  const checker = run.agents.find((a) => a.name === 'fact_checker');
  const used = run.revision_count;
  const max = run.max_revisions;
  const approved = run.fact_check_approved === true;
  const rejected = run.fact_check_approved === false && (run.status === 'awaiting_approval' || run.status === 'approved');
  const writerAttempts = writer?.attempts ?? 0;
  const checkerAttempts = checker?.attempts ?? 0;

  let headline = 'No fact-check rejection yet';
  let detail = 'If the Fact-checker rejects a draft, LangGraph routes it back to the Writer (up to 3 automatic revisions).';
  let tone = 'border-white/[0.07]';
  let badge = <span className="chip">Ready</span>;

  if (rejected) {
    headline = `Not verified — maximum revisions (${max}) reached`;
    detail = `${used} automatic revision${used === 1 ? '' : 's'} were used, but the latest draft still has unresolved fact-check issues. It continues to editing and human review as an unverified article.`;
    tone = 'border-orange-400/30 bg-orange-500/[0.05]';
    badge = <span className="rounded-full bg-orange-500/15 px-2.5 py-1 text-[11px] font-semibold text-orange-300 ring-1 ring-inset ring-orange-400/25">UNVERIFIED</span>;
  } else if (approved) {
    headline = `Passed fact-check after ${used} revision${used === 1 ? '' : 's'}`;
    detail = `The Fact-checker approved draft v${checker?.details?.draft_version ?? run.revision_count + 1}. The loop is closed for this cycle.`;
    tone = 'border-emerald-400/25 bg-emerald-500/[0.04]';
    badge = <span className="rounded-full bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 ring-1 ring-inset ring-emerald-400/25">VERIFIED</span>;
  } else if (checkerAttempts > 0) {
    headline = 'Fact-checker requested a revision';
    detail = 'The rejected draft was sent back to the Writer. A new draft will be fact-checked again before the pipeline can continue.';
    tone = 'border-amber-400/25 bg-amber-500/[0.05]';
    badge = <span className="rounded-full bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-300 ring-1 ring-inset ring-amber-400/25">IN LOOP</span>;
  } else if (writerAttempts > 0) {
    headline = 'Draft awaiting fact-check';
    detail = 'The Writer has produced a draft. The Fact-checker will verify its claims against the research corpus next.';
    tone = 'border-sky-400/20 bg-sky-500/[0.04]';
    badge = <span className="chip border-sky-400/20 text-sky-300">In progress</span>;
  }

  return (
    <section className={`rounded-2xl border p-4 sm:p-5 ${tone}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-amber-500/10 text-amber-300 ring-1 ring-inset ring-amber-400/20">
            <Repeat2 className="h-4 w-4" />
          </span>
          <div>
            <p className="text-[10.5px] font-semibold uppercase tracking-[0.16em] text-slate-500">Conditional revision loop</p>
            <h2 className="mt-0.5 text-[15px] font-semibold text-white">{approved ? headline : rejected ? headline : 'Fact-checker ⇄ Writer'}</h2>
          </div>
        </div>
        {badge}
      </div>

      <div className="mt-4 flex flex-col items-stretch gap-2 sm:flex-row sm:items-center">
        <div className="flex flex-1 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-ink-900/60 px-3 py-2.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-cyan-500/10 text-cyan-300">
            <AgentIcon name="writer" className="h-3.5 w-3.5" />
          </span>
          <div className="min-w-0">
            <p className="text-xs font-semibold text-slate-200">Writer</p>
            <p className="text-[11px] text-slate-500">{writerAttempts} draft attempt{writerAttempts === 1 ? '' : 's'}</p>
          </div>
        </div>
        <div className="flex items-center justify-center gap-1.5 px-1 text-[10.5px] font-medium text-slate-500">
          <span className="hidden sm:inline">draft</span>
          <ArrowRight className="h-4 w-4 text-slate-500" />
        </div>
        <div className="flex flex-1 items-center gap-2.5 rounded-xl border border-white/[0.08] bg-ink-900/60 px-3 py-2.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-500/10 text-amber-300">
            <AgentIcon name="fact_checker" className="h-3.5 w-3.5" />
          </span>
          <div className="min-w-0">
            <p className="text-xs font-semibold text-slate-200">Fact-checker</p>
            <p className="text-[11px] text-slate-500">{checkerAttempts} verification pass{checkerAttempts === 1 ? '' : 'es'}</p>
          </div>
        </div>
      </div>
      <div className="mt-2 flex items-center gap-2 rounded-xl border border-dashed border-amber-400/20 bg-amber-500/[0.03] px-3 py-2 text-[11.5px] text-amber-200/80">
        <RotateCcw className="h-3.5 w-3.5 shrink-0 text-amber-300" />
        <span>
          If rejected: <span className="font-semibold text-amber-100">Fact-checker → Writer</span> with concrete revision
          instructions, up to {max} automatic revision{max === 1 ? '' : 's'}.
        </span>
      </div>

      <p className="mt-3 text-[12.5px] leading-relaxed text-slate-400">{detail}</p>

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] font-medium text-slate-500">Auto revisions</span>
          {Array.from({ length: max }).map((_, idx) => (
            <span
              key={idx}
              className={`h-2 w-5 rounded-full transition ${
                idx < used
                  ? rejected
                    ? 'bg-orange-400'
                    : approved
                      ? 'bg-emerald-400'
                      : 'bg-amber-400'
                  : 'bg-white/[0.08]'
              }`}
            />
          ))}
          <span className="font-mono text-[11px] text-slate-400">{used}/{max}</span>
        </div>
        <span className="text-slate-700">·</span>
        <span className="text-[11px] text-slate-500">
          Human revision cycle <span className="font-mono text-slate-300">{run.human_revision_count}</span>
        </span>
        {run.fact_check_status ? (
          <FactCheckStatusBadge status={run.fact_check_status} approved={run.fact_check_approved} />
        ) : null}
      </div>
    </section>
  );
}

export default function PipelinePage() {
  const { run, events, connected } = useRunOutlet();
  const activityRef = useRef<HTMLDivElement | null>(null);
  const visibleEvents = useMemo(() => events.slice(-140), [events]);

  useEffect(() => {
    const el = activityRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [visibleEvents.length]);

  const awaiting = run.status === 'awaiting_approval';
  const latestRevisionEvent = [...events].reverse().find((e) => e.type === 'revision_requested');

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
      <div className="space-y-5">
        <RevisionLoopPanel run={run} />

        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="text-lg font-bold tracking-tight text-white">Agent pipeline</h2>
            <p className="mt-0.5 text-sm text-slate-500">
              Statuses, durations and summaries below come from real backend execution events.
            </p>
          </div>
          <span className="text-xs text-slate-500">
            {run.agents.filter((a) => a.status === 'completed').length}/{run.agents.length} completed
          </span>
        </div>

        {latestRevisionEvent && run.revision_count > 0 ? (
          <div className="flex items-start gap-2.5 rounded-xl border border-amber-400/20 bg-amber-500/[0.05] px-3.5 py-3 text-xs text-amber-100/85">
            <Repeat2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
            <div>
              <span className="font-semibold text-amber-100">Latest loop event: </span>
              {latestRevisionEvent.message}
            </div>
          </div>
        ) : null}

        <ol className="space-y-0">
          {run.agents.map((agent, idx) => (
            <AgentCard key={agent.name} agent={agent} index={idx} runId={run.run_id} awaiting={awaiting} />
          ))}
        </ol>
      </div>

      <aside className="space-y-5">
        {awaiting ? (
          <section className="card overflow-hidden border-violet-400/25">
            <div className="bg-gradient-to-br from-violet-500/[0.14] to-indigo-500/[0.05] p-5">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-violet-200">
                <UserCheck className="h-4 w-4" /> Decision needed
              </div>
              <h3 className="mt-2 text-lg font-bold text-white">Review before publishing</h3>
              <p className="mt-1.5 text-[13px] leading-relaxed text-slate-300">
                Read the article, inspect its sources and fact-check report, then approve it or send feedback to the
                Writer.
              </p>
              <div className="mt-4 flex flex-col gap-2">
                <Link to={`/runs/${run.run_id}/approval`} className="btn-primary w-full">
                  Review &amp; Approve <ArrowRight className="h-4 w-4" />
                </Link>
                <div className="grid grid-cols-2 gap-2">
                  <Link to={`/runs/${run.run_id}/article`} className="btn-secondary px-3 py-2 text-xs">
                    <FileText className="h-3.5 w-3.5" /> Article
                  </Link>
                  <Link to={`/runs/${run.run_id}/fact-check`} className="btn-secondary px-3 py-2 text-xs">
                    <ShieldCheck className="h-3.5 w-3.5" /> Fact-check
                  </Link>
                </div>
              </div>
            </div>
          </section>
        ) : null}

        <section className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3.5">
            <div>
              <h2 className="text-sm font-bold text-white">Live activity</h2>
              <p className="mt-0.5 text-[11px] text-slate-500">Persisted backend events (SSE)</p>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2 py-1 text-[10.5px] font-semibold ring-1 ring-inset ${
                connected
                  ? 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/20'
                  : run.status === 'running' || run.status === 'queued'
                    ? 'bg-amber-500/10 text-amber-300 ring-amber-400/20'
                    : 'bg-white/[0.04] text-slate-400 ring-white/10'
              }`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${connected ? 'animate-pulse bg-emerald-400' : 'bg-slate-500'}`} />
              {connected ? 'Live' : run.status === 'running' || run.status === 'queued' ? 'Connecting' : 'Idle'}
            </span>
          </div>
          <div ref={activityRef} className="max-h-[520px] overflow-y-auto p-2.5">
            {visibleEvents.length === 0 ? (
              <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
                {run.status === 'queued' || run.status === 'running' ? (
                  <Loader2 className="h-5 w-5 animate-spin text-sky-300" />
                ) : (
                  <CircleDot className="h-5 w-5 text-slate-600" />
                )}
                <p className="text-xs text-slate-500">
                  {run.status === 'queued' || run.status === 'running'
                    ? 'Waiting for the first backend event…'
                    : 'No events are available for this run.'}
                </p>
              </div>
            ) : (
              <ul className="space-y-1.5">
                {visibleEvents.map((event) => (
                  <EventRow key={event.id} event={event} />
                ))}
              </ul>
            )}
          </div>
        </section>

        <section className="card p-4">
          <h2 className="text-sm font-bold text-white">Run facts</h2>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Run ID</dt>
              <dd className="font-mono text-slate-300" title={run.run_id}>{shortId(run.run_id)}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Execution mode</dt>
              <dd className={run.is_demo ? 'font-medium text-fuchsia-300' : 'font-medium text-slate-200'}>
                {run.is_demo ? 'Fixture demo' : 'Live · DeepSeek'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Sources</dt>
              <dd className="font-medium text-slate-200">{run.source_count}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Draft / revisions</dt>
              <dd className="font-medium text-slate-200">
                v{run.revision_count + 1} · {run.revision_count}/{run.max_revisions} auto
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Human revision cycles</dt>
              <dd className="font-medium text-slate-200">{run.human_revision_count}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Words</dt>
              <dd className="font-medium text-slate-200">{run.word_count ? formatNumber(run.word_count) : '—'}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-slate-500">Last update</dt>
              <dd className="text-right text-slate-300">{formatDateTime(run.updated_at)}</dd>
            </div>
          </dl>
          {run.error_message ? (
            <p className="mt-3 rounded-lg border border-rose-400/20 bg-rose-500/[0.06] p-2.5 text-[11.5px] leading-relaxed text-rose-200">
              {truncate(run.error_message, 260)}
            </p>
          ) : null}
        </section>
      </aside>
    </div>
  );
}
