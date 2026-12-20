import { useEffect, useRef } from 'react';
import { Link, NavLink, Outlet, useLocation, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  ChevronRight,
  FileText,
  FlaskConical,
  Globe,
  Radio,
  RotateCcw,
  ShieldCheck,
  UserCheck,
  Workflow,
} from 'lucide-react';
import { useRun } from '../hooks/useRun';
import { useRunEvents } from '../hooks/useRunEvents';
import type { RunOutletContext } from '../hooks/useRunOutlet';
import { AgentIcon } from '../components/AgentIcon';
import { DemoBadge, FactCheckStatusBadge, RunStatusBadge } from '../components/StatusBadge';
import { formatDateTime, formatNumber, shortId, stageLabel } from '../lib/format';

function tabClass({ isActive }: { isActive: boolean }) {
  return [
    'relative flex shrink-0 items-center gap-2 px-3.5 py-3 text-sm font-medium transition sm:px-4',
    isActive ? 'text-white' : 'text-slate-400 hover:text-slate-200',
  ].join(' ');
}

function tabUnderline(isActive: boolean) {
  return (
    <span
      className={`absolute inset-x-2 bottom-0 h-0.5 rounded-full transition ${
        isActive ? 'bg-gradient-to-r from-electric-400 to-accent-400' : 'bg-transparent'
      }`}
    />
  );
}

export default function RunLayout() {
  const { runId } = useParams<{ runId: string }>();
  const location = useLocation();
  const { run, loading, error, reload } = useRun(runId);
  const { events, connected } = useRunEvents(runId);
  const debounceRef = useRef<number | null>(null);

  // Reload the persisted run view whenever real backend events arrive (debounced).
  useEffect(() => {
    if (!events.length) return;
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      void reload(true);
    }, 120);
    return () => {
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, [events, reload]);

  // Polling fallback for queued/running runs (covers SSE reconnect windows or proxies that buffer streams).
  useEffect(() => {
    if (!run) return;
    const active = run.status === 'queued' || run.status === 'running';
    if (!active && connected) return;
    if (run.status === 'approved' || run.status === 'failed') return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void reload(true);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [run, connected, reload]);

  if (loading && !run) {
    return (
      <div className="space-y-5">
        <div className="card space-y-4 p-6">
          <div className="skeleton h-4 w-48" />
          <div className="skeleton h-8 w-3/4" />
          <div className="skeleton h-2 w-full" />
          <div className="flex gap-3">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="skeleton h-8 w-24" />
            ))}
          </div>
        </div>
        <div className="card p-6">
          <div className="skeleton h-24 w-full" />
        </div>
      </div>
    );
  }

  if (!run) {
    return (
      <div className="card mx-auto max-w-xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-500/10 ring-1 ring-inset ring-rose-400/25">
          <AlertTriangle className="h-5 w-5 text-rose-300" />
        </div>
        <h1 className="mt-4 text-xl font-bold text-white">Research run unavailable</h1>
        <p className="mt-2 text-sm leading-relaxed text-slate-400">
          {error ?? 'This research run does not exist or could not be loaded.'}
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-3">
          <button type="button" className="btn-secondary" onClick={() => void reload()}>
            <RotateCcw className="h-4 w-4" /> Retry
          </button>
          <Link to="/" className="btn-primary">
            Back to dashboard
          </Link>
        </div>
      </div>
    );
  }

  const onApprovalTab = location.pathname.endsWith('/approval');
  const awaiting = run.status === 'awaiting_approval';
  const failed = run.status === 'failed';
  const failedAgent = run.agents.find((a) => a.status === 'failed');
  const context: RunOutletContext = { run, events, connected, reloadRun: reload };

  return (
    <div className="space-y-5">
      <div className="card overflow-hidden">
        <div className="relative p-5 sm:p-6">
          <div className="pointer-events-none absolute -right-20 -top-24 h-56 w-56 rounded-full bg-indigo-500/10 blur-3xl" />
          <div className="relative">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <Link to="/" className="transition hover:text-slate-300">
                Research runs
              </Link>
              <ChevronRight className="h-3.5 w-3.5" />
              <span className="font-mono text-slate-400">{shortId(run.run_id)}</span>
              <span className="ml-1 flex flex-wrap items-center gap-2">
                {run.is_demo ? <DemoBadge /> : (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-500/10 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-indigo-300 ring-1 ring-inset ring-indigo-400/20">
                    Live run
                  </span>
                )}
                <RunStatusBadge status={run.status} />
                {run.fact_check_status ? (
                  <FactCheckStatusBadge status={run.fact_check_status} approved={run.fact_check_approved} />
                ) : null}
              </span>
              <span className="ml-auto hidden items-center gap-1.5 text-[11px] text-slate-500 sm:inline-flex">
                <Radio className={`h-3.5 w-3.5 ${connected ? 'text-emerald-400' : 'text-slate-600'}`} />
                {connected ? 'Live events connected' : run.status === 'running' || run.status === 'queued' ? 'Reconnecting…' : 'Event stream idle'}
              </span>
            </div>

            <div className="mt-3 flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
              <div className="min-w-0">
                <h1 className="text-balance text-xl font-bold leading-snug tracking-tight text-white sm:text-2xl">
                  {run.article_title ?? run.topic}
                </h1>
                {run.article_title && run.article_title.toLowerCase() !== run.topic.toLowerCase() ? (
                  <p className="mt-1.5 max-w-3xl text-sm leading-relaxed text-slate-400">{run.topic}</p>
                ) : null}
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
                  <span>{run.target_audience}</span>
                  <span>Target: {formatNumber(run.target_word_count)} words</span>
                  <span>{run.writing_style}</span>
                  <span>Started {formatDateTime(run.created_at)}</span>
                </div>
              </div>
            </div>

            <div className="mt-5">
              <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-medium text-slate-300">
                  {failed ? 'Pipeline stopped' : `${stageLabel(run.current_stage)} · ${run.agents_completed}/${run.agents_total} agents completed`}
                </span>
                <span className="font-mono text-slate-400">{run.progress_percent}%</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                <div
                  className={`h-full rounded-full transition-all duration-700 ${
                    failed
                      ? 'bg-rose-400/70'
                      : run.status === 'approved'
                        ? 'bg-gradient-to-r from-emerald-400 to-teal-400'
                        : awaiting
                          ? 'bg-gradient-to-r from-amber-400 via-orange-400 to-amber-400'
                          : 'bg-gradient-to-r from-electric-400 via-indigo-400 to-accent-400'
                  }`}
                  style={{ width: `${Math.max(run.progress_percent, failed ? 10 : 3)}%` }}
                />
              </div>
            </div>
          </div>
        </div>

        <nav className="no-scrollbar flex overflow-x-auto border-t border-white/[0.06] bg-ink-900/40 px-1 sm:px-2" aria-label="Run sections">
          <NavLink to={`/runs/${run.run_id}`} end className={tabClass}>
            {({ isActive }) => (
              <>
                <Workflow className="h-4 w-4" /> Pipeline
                {tabUnderline(isActive)}
              </>
            )}
          </NavLink>
          <NavLink to={`/runs/${run.run_id}/sources`} className={tabClass}>
            {({ isActive }) => (
              <>
                <Globe className="h-4 w-4" /> Sources
                <span className="rounded-md bg-white/[0.07] px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                  {run.source_count}
                </span>
                {tabUnderline(isActive)}
              </>
            )}
          </NavLink>
          <NavLink to={`/runs/${run.run_id}/article`} className={tabClass}>
            {({ isActive }) => (
              <>
                <FileText className="h-4 w-4" /> Article
                {tabUnderline(isActive)}
              </>
            )}
          </NavLink>
          <NavLink to={`/runs/${run.run_id}/fact-check`} className={tabClass}>
            {({ isActive }) => (
              <>
                <ShieldCheck className="h-4 w-4" /> Fact-check
                {run.fact_check_approved === false && (run.fact_check_status || run.status === 'awaiting_approval') ? (
                  <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
                ) : null}
                {tabUnderline(isActive)}
              </>
            )}
          </NavLink>
          <NavLink to={`/runs/${run.run_id}/approval`} className={tabClass}>
            {({ isActive }) => (
              <>
                <UserCheck className="h-4 w-4" /> Approval
                {awaiting ? <span className="h-2 w-2 animate-pulse rounded-full bg-amber-400" /> : null}
                {run.status === 'approved' ? <span className="h-2 w-2 rounded-full bg-emerald-400" /> : null}
                {tabUnderline(isActive)}
              </>
            )}
          </NavLink>
        </nav>
      </div>

      {run.is_demo ? (
        <div className="flex items-start gap-3 rounded-2xl border border-fuchsia-400/25 bg-fuchsia-500/[0.07] p-4 text-sm">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0 text-fuchsia-300" />
          <div>
            <p className="font-semibold text-fuchsia-100">Demonstration data — not a live DeepSeek run</p>
            <p className="mt-0.5 text-[13px] leading-relaxed text-fuchsia-200/75">
              This example run was generated by executing the real DevDigest LangGraph pipeline with fixture-backed
              LLM responses so the workflow, revision loop and human approval can be inspected without an API key.
              Agent outputs and trace spans are labelled as demo/fixture data.
            </p>
          </div>
        </div>
      ) : null}

      {failed ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-rose-400/25 bg-rose-500/[0.08] p-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-3 text-sm">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
            <div>
              <p className="font-semibold text-rose-100">
                Pipeline failed{failedAgent ? ` in ${failedAgent.label}` : ''}
              </p>
              <p className="mt-0.5 break-words text-[13px] leading-relaxed text-rose-200/85">
                {run.error_message ?? 'An unexpected error stopped the pipeline.'}
              </p>
              <p className="mt-1 text-xs text-rose-200/60">
                No downstream agent was executed and this run is never reported as completed. Check the backend logs
                or your DeepSeek configuration, then start a new run.
              </p>
            </div>
          </div>
          <Link to="/new" className="btn-secondary shrink-0 border-rose-300/20 bg-rose-500/10 text-rose-100">
            Start a new run
          </Link>
        </div>
      ) : null}

      {awaiting && !onApprovalTab ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-amber-400/25 bg-gradient-to-r from-amber-500/[0.09] to-orange-500/[0.05] p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-amber-500/15 ring-1 ring-inset ring-amber-400/25">
              <UserCheck className="h-4 w-4 text-amber-300" />
            </span>
            <div>
              <p className="text-sm font-semibold text-amber-100">The article is ready for your review</p>
              <p className="mt-0.5 text-xs leading-relaxed text-amber-200/75">
                {run.fact_check_approved
                  ? 'Automated fact-checking passed. Review the article, sources and report before approving.'
                  : 'Automated fact-checking did not fully pass. Review the unresolved issues before deciding.'}
              </p>
            </div>
          </div>
          <Link to={`/runs/${run.run_id}/approval`} className="btn-primary shrink-0">
            Review &amp; Approve <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      ) : null}

      <Outlet context={context} />
    </div>
  );
}
