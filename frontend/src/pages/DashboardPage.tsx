import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FilePlus2,
  FileText,
  Globe,
  KeyRound,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Workflow,
} from 'lucide-react';
import { api, errorMessage } from '../services/api';
import type { HealthResponse, RunListResponse, RunSummary } from '../types';
import { DemoBadge, FactCheckStatusBadge, RunStatusBadge } from '../components/StatusBadge';
import { AgentIcon } from '../components/AgentIcon';
import { formatNumber, formatShortDate, stageLabel, timeAgo, truncate } from '../lib/format';

const AGENT_OVERVIEW = [
  { name: 'researcher', label: 'Researcher', blurb: 'Real sources, extracted findings, verified quotes' },
  { name: 'critical_analysis', label: 'Critical Analyst', blurb: 'Positions, conflicts, evidence quality, conditional conclusions' },
  { name: 'outliner', label: 'Outliner', blurb: 'Thesis-driven structure with source-linked claims' },
  { name: 'writer', label: 'Writer', blurb: 'Cited Markdown article, revised on rejection' },
  { name: 'fact_checker', label: 'Fact-checker', blurb: 'Claim-by-claim verification against the corpus' },
  { name: 'editor', label: 'Editor', blurb: 'Clarity and flow without altering facts or citations' },
  { name: 'seo_agent', label: 'SEO Agent', blurb: 'Honest metadata: title, description, slug, tags' },
  { name: 'human_approval', label: 'Human approval', blurb: 'Nothing is finalized until you decide' },
];

function StatCard({
  label,
  value,
  hint,
  icon,
  tone,
}: {
  label: string;
  value: string;
  hint: string;
  icon: React.ReactNode;
  tone: string;
}) {
  return (
    <div className="card p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">{label}</p>
          <p className="mt-1.5 text-2xl font-bold tracking-tight text-white">{value}</p>
        </div>
        <span className={`flex h-9 w-9 items-center justify-center rounded-xl ring-1 ring-inset ${tone}`}>{icon}</span>
      </div>
      <p className="mt-2 text-xs text-slate-500">{hint}</p>
    </div>
  );
}

function RunRow({ run }: { run: RunSummary }) {
  return (
    <Link
      to={`/runs/${run.run_id}`}
      className="card card-hover group block p-4 sm:p-5"
      aria-label={`Open research run: ${run.topic}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        {run.is_demo ? <DemoBadge /> : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-500/10 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-indigo-300 ring-1 ring-inset ring-indigo-400/20">
            <Sparkles className="h-3 w-3" /> Live run
          </span>
        )}
        <RunStatusBadge status={run.status} />
        {run.fact_check_approved === false && run.status !== 'failed' ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2.5 py-1 text-[11px] font-semibold text-amber-300 ring-1 ring-inset ring-amber-400/20">
            <AlertTriangle className="h-3 w-3" /> Unverified
          </span>
        ) : null}
        <span className="ml-auto text-xs text-slate-500">{timeAgo(run.created_at)}</span>
      </div>

      <h3 className="mt-3 text-[15px] font-semibold leading-snug text-slate-100 transition group-hover:text-white sm:text-base">
        {run.topic}
      </h3>
      {run.article_title && !run.topic.toLowerCase().includes(run.article_title.toLowerCase().slice(0, 18)) ? (
        <p className="mt-1 text-xs text-slate-500">Article: {truncate(run.article_title, 96)}</p>
      ) : null}

      <div className="mt-4">
        <div className="mb-1.5 flex items-center justify-between text-[11px] font-medium text-slate-500">
          <span>{run.status === 'failed' ? 'Stopped' : stageLabel(run.current_stage)}</span>
          <span className="font-mono">{run.progress_percent}%</span>
        </div>
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              run.status === 'failed'
                ? 'bg-rose-400/70'
                : run.status === 'approved'
                  ? 'bg-gradient-to-r from-emerald-400 to-teal-400'
                  : run.status === 'awaiting_approval'
                    ? 'bg-gradient-to-r from-amber-400 to-orange-400'
                    : 'bg-gradient-to-r from-electric-400 to-accent-400'
            }`}
            style={{ width: `${Math.max(run.progress_percent, run.status === 'failed' ? 12 : 3)}%` }}
          />
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-400">
        <span className="inline-flex items-center gap-1.5">
          <Globe className="h-3.5 w-3.5 text-slate-500" /> {run.source_count} sources
        </span>
        <span className="inline-flex items-center gap-1.5">
          <FileText className="h-3.5 w-3.5 text-slate-500" /> {run.word_count ? `${formatNumber(run.word_count)} words` : 'No article yet'}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <RefreshCw className="h-3.5 w-3.5 text-slate-500" /> {run.revision_count}/{run.max_revisions} revisions
        </span>
        {run.error_message ? (
          <span className="inline-flex items-center gap-1.5 text-rose-300">
            <AlertTriangle className="h-3.5 w-3.5" /> {truncate(run.error_message, 60)}
          </span>
        ) : null}
        {run.status === 'awaiting_approval' ? (
          <span className="ml-auto inline-flex items-center gap-1.5 font-semibold text-amber-300 transition group-hover:text-amber-200">
            Review &amp; approve <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" />
          </span>
        ) : (
          <span className="ml-auto inline-flex items-center gap-1 text-slate-500 transition group-hover:text-slate-300">
            Open run <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" />
          </span>
        )}
      </div>
    </Link>
  );
}

export default function DashboardPage() {
  const [data, setData] = useState<RunListResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [healthFailed, setHealthFailed] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    else setRefreshing(true);
    try {
      const [runs, healthData] = await Promise.all([api.listRuns(100), api.health().catch(() => null)]);
      setData(runs);
      if (healthData) {
        setHealth(healthData);
        setHealthFailed(false);
      } else {
        setHealthFailed(true);
      }
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (!document.hidden) void load(true);
    }, 7000);
    return () => window.clearInterval(timer);
  }, [load]);

  const runs = data?.runs ?? [];
  const inProgress = runs.filter((r) => r.status === 'running' || r.status === 'queued').length;
  const awaiting = runs.filter((r) => r.status === 'awaiting_approval').length;
  const approved = runs.filter((r) => r.status === 'approved').length;
  const totalSources = runs.reduce((sum, r) => sum + r.source_count, 0);
  const articles = runs.filter((r) => r.article_title).slice(0, 5);
  const liveConfigured = health?.llm_configured ?? true;

  return (
    <div className="space-y-6">
      {/* Hero */}
      <section className="relative overflow-hidden rounded-3xl border border-white/[0.08] bg-ink-850/70 p-6 shadow-card sm:p-8">
        <div className="bg-grid-faint pointer-events-none absolute inset-0 opacity-60" />
        <div className="pointer-events-none absolute -right-24 -top-28 h-72 w-72 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-32 right-24 h-64 w-64 rounded-full bg-violet-500/10 blur-3xl" />
        <div className="relative flex flex-col gap-8 lg:flex-row lg:items-end lg:justify-between">
          <div className="max-w-2xl">
            <p className="inline-flex items-center gap-2 rounded-full border border-indigo-400/20 bg-indigo-500/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-indigo-200">
              <Sparkles className="h-3.5 w-3.5" /> Research workspace
            </p>
            <h1 className="mt-4 text-balance text-3xl font-extrabold tracking-tight text-white sm:text-4xl">
              Welcome to DevDigest
            </h1>
            <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-slate-400">
              Turn a technology question into a cited, fact-checked technical article. Seven specialized agents
              research, debate, draft and verify — then <span className="font-medium text-slate-200">you</span> decide
              whether it is ready.
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <Link to="/new" className="btn-primary">
                <FilePlus2 className="h-4 w-4" /> New Research
              </Link>
              <button type="button" onClick={() => void load(true)} className="btn-secondary" disabled={refreshing}>
                {refreshing ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
                Refresh
              </button>
            </div>
          </div>

          <div className="hidden w-full max-w-xs shrink-0 grid-cols-1 gap-2 rounded-2xl border border-white/[0.07] bg-ink-900/70 p-4 backdrop-blur-sm xl:grid">
            <p className="mb-1 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-slate-500">
              One question, seven specialists
            </p>
            {['Researcher', 'Critical Analyst', 'Outliner', 'Writer ⇄ Fact-checker', 'Editor → SEO', 'Human approval'].map(
              (item, idx) => (
                <div key={item} className="flex items-center gap-2.5 text-xs text-slate-300">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500/30 to-violet-500/20 font-mono text-[10px] text-indigo-200 ring-1 ring-inset ring-indigo-400/20">
                    {idx + 1}
                  </span>
                  {item}
                </div>
              ),
            )}
          </div>
        </div>
      </section>

      {/* Banners */}
      {healthFailed || error ? (
        <div className="flex items-start gap-3 rounded-2xl border border-rose-400/25 bg-rose-500/[0.08] p-4 text-sm text-rose-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
          <div>
            <p className="font-semibold text-rose-100">Backend connection problem</p>
            <p className="mt-0.5 text-rose-200/80">
              {error ?? 'Cannot reach the FastAPI backend on http://127.0.0.1:8000. Start it with the PowerShell command from the README.'}
            </p>
          </div>
        </div>
      ) : null}

      {!healthFailed && health && !liveConfigured && !loading ? (
        <div className="flex flex-col gap-3 rounded-2xl border border-amber-400/25 bg-amber-500/[0.07] p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3 text-sm">
            <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
            <div>
              <p className="font-semibold text-amber-100">DeepSeek API key not configured</p>
              <p className="mt-0.5 text-amber-200/75">
                Live research needs <code className="kbd">DEEPSEEK_API_KEY</code> in <code className="kbd">.env</code>.
                Add your key and restart the backend. You can still inspect the clearly labelled demonstration run below.
              </p>
            </div>
          </div>
          <Link to="/new" className="btn-secondary shrink-0 border-amber-300/20 bg-amber-500/10 text-amber-100 hover:bg-amber-500/15">
            Setup details <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      ) : null}

      {/* Stats */}
      <section className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <StatCard
          label="Research runs"
          value={loading ? '—' : formatNumber(data?.total ?? 0)}
          hint={`${inProgress} currently running or queued`}
          icon={<Workflow className="h-4 w-4" />}
          tone="bg-indigo-500/10 text-indigo-300 ring-indigo-400/20"
        />
        <StatCard
          label="Awaiting approval"
          value={loading ? '—' : formatNumber(awaiting)}
          hint={awaiting ? 'Your review is required' : 'Nothing waiting for you'}
          icon={<Clock className="h-4 w-4" />}
          tone="bg-amber-500/10 text-amber-300 ring-amber-400/20"
        />
        <StatCard
          label="Approved articles"
          value={loading ? '—' : formatNumber(approved)}
          hint="Human-approved, ready to publish"
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="bg-emerald-500/10 text-emerald-300 ring-emerald-400/20"
        />
        <StatCard
          label="Sources analyzed"
          value={loading ? '—' : formatNumber(totalSources)}
          hint="Real web pages across all runs"
          icon={<Globe className="h-4 w-4" />}
          tone="bg-sky-500/10 text-sky-300 ring-sky-400/20"
        />
      </section>

      {/* Main grid */}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section className="space-y-4">
          <div className="flex items-end justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold tracking-tight text-white">Recent research</h2>
              <p className="mt-0.5 text-sm text-slate-500">Every run keeps its sources, drafts, fact-checks and traces.</p>
            </div>
            <Link to="/new" className="btn-secondary hidden sm:inline-flex">
              <FilePlus2 className="h-4 w-4" /> New Research
            </Link>
          </div>

          {loading ? (
            <div className="space-y-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="card space-y-3 p-5">
                  <div className="skeleton h-5 w-36" />
                  <div className="skeleton h-5 w-3/4" />
                  <div className="skeleton h-2 w-full" />
                  <div className="skeleton h-4 w-1/2" />
                </div>
              ))}
            </div>
          ) : error ? (
            <div className="card p-6 text-center">
              <AlertTriangle className="mx-auto h-6 w-6 text-rose-300" />
              <p className="mt-2 text-sm text-slate-300">{error}</p>
              <button type="button" className="btn-secondary mt-4" onClick={() => void load()}>
                <RefreshCw className="h-4 w-4" /> Try again
              </button>
            </div>
          ) : runs.length === 0 ? (
            <div className="card relative overflow-hidden p-8 text-center">
              <div className="pointer-events-none absolute inset-0 bg-grid-faint opacity-50" />
              <div className="relative mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500/25 to-violet-500/20 ring-1 ring-inset ring-indigo-400/25">
                <FileText className="h-5 w-5 text-indigo-200" />
              </div>
              <h3 className="relative mt-4 text-lg font-semibold text-white">Start your first research run</h3>
              <p className="relative mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-400">
                Ask a real technology question — like “Is FastAPI better than Django for modern APIs?” — and watch
                the agents research, argue, draft, fact-check and revise.
              </p>
              <Link to="/new" className="btn-primary relative mt-5">
                <FilePlus2 className="h-4 w-4" /> Start a research run
              </Link>
            </div>
          ) : (
            <div className="space-y-3">
              {runs.map((run) => (
                <RunRow key={run.run_id} run={run} />
              ))}
            </div>
          )}
        </section>

        <aside className="space-y-6">
          <section className="card p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold tracking-tight text-white">Articles</h2>
              <ShieldCheck className="h-4 w-4 text-slate-500" />
            </div>
            <p className="mt-1 text-xs text-slate-500">Drafts that passed fact-checking and reached review or approval.</p>
            {loading ? (
              <div className="mt-4 space-y-3">
                <div className="skeleton h-12 w-full" />
                <div className="skeleton h-12 w-full" />
              </div>
            ) : articles.length === 0 ? (
              <p className="mt-4 rounded-xl border border-dashed border-white/10 p-4 text-center text-xs text-slate-500">
                No articles yet. Completed drafts will appear here with their verification status.
              </p>
            ) : (
              <ul className="mt-4 space-y-2.5">
                {articles.map((run) => (
                  <li key={run.run_id}>
                    <Link
                      to={`/runs/${run.run_id}/article`}
                      className="block rounded-xl border border-white/[0.06] bg-white/[0.02] p-3 transition hover:border-white/15 hover:bg-white/[0.05]"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-[13px] font-semibold leading-snug text-slate-200">
                          {truncate(run.article_title ?? run.topic, 80)}
                        </p>
                        <ArrowRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" />
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                        <FactCheckStatusBadge status={run.fact_check_status} approved={run.fact_check_approved} />
                        <span>{formatNumber(run.word_count)} words</span>
                        <span>·</span>
                        <span>{formatShortDate(run.created_at)}</span>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card p-5">
            <h2 className="text-sm font-bold tracking-tight text-white">How DevDigest works</h2>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">
              A real multi-agent graph — not one prompt. Each agent has its own prompt, structured output and
              failure handling.
            </p>
            <ul className="mt-4 space-y-3">
              {AGENT_OVERVIEW.map((agent, idx) => (
                <li key={agent.name} className="flex items-start gap-3">
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-indigo-300">
                    <AgentIcon name={agent.name} className="h-3.5 w-3.5" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-200">
                      <span className="mr-1.5 font-mono text-[10px] text-slate-500">{idx + 1}</span>
                      {agent.label}
                    </p>
                    <p className="mt-0.5 text-[11.5px] leading-snug text-slate-500">{agent.blurb}</p>
                  </div>
                </li>
              ))}
            </ul>
            <div className="mt-4 rounded-xl border border-violet-400/15 bg-violet-500/[0.06] p-3 text-[11.5px] leading-relaxed text-violet-200/80">
              <span className="font-semibold text-violet-100">Grounded by design:</span> every citation maps to a real
              retrieved page, and the Fact-checker can send drafts back to the Writer up to 3 times. If issues remain,
              the article stays marked unverified and you see exactly what is unresolved.
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}
