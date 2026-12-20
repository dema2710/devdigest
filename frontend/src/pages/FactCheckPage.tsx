import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileText,
  GitBranch,
  HelpCircle,
  Link2,
  ListChecks,
  Loader2,
  MessageSquare,
  RefreshCw,
  Repeat2,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  XCircle,
} from 'lucide-react';
import { api, errorMessage } from '../services/api';
import { useRunOutlet } from '../hooks/useRunOutlet';
import type { ClaimStatus, FactCheckClaim, FactCheckResponse, FactCheckReport } from '../types';
import { Pill } from '../components/StatusBadge';
import {
  CLAIM_STATUS_META,
  factCheckStatusMeta,
  formatDateTime,
  formatNumber,
  revisionReasonLabel,
  truncate,
} from '../lib/format';

const STATUS_ICONS: Record<ClaimStatus, typeof CheckCircle2> = {
  VERIFIED: CheckCircle2,
  PARTIALLY_SUPPORTED: AlertCircle,
  UNSUPPORTED: AlertTriangle,
  CONTRADICTED: XCircle,
};

type FilterValue = 'ALL' | 'ATTENTION' | ClaimStatus;

const FILTERS: { value: FilterValue; label: string }[] = [
  { value: 'ALL', label: 'All claims' },
  { value: 'ATTENTION', label: 'Needs attention' },
  { value: 'VERIFIED', label: 'Verified' },
  { value: 'PARTIALLY_SUPPORTED', label: 'Partially supported' },
  { value: 'UNSUPPORTED', label: 'Unsupported' },
  { value: 'CONTRADICTED', label: 'Contradicted' },
];

function RefChips({ refs, tone = 'slate' }: { refs: number[]; tone?: 'slate' | 'emerald' | 'amber' }) {
  if (!refs.length) return <span className="text-[11px] italic text-slate-600">none</span>;
  const style =
    tone === 'emerald'
      ? 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/20'
      : tone === 'amber'
        ? 'bg-amber-500/10 text-amber-300 ring-amber-400/20'
        : 'bg-white/[0.06] text-slate-300 ring-white/10';
  return (
    <span className="inline-flex flex-wrap gap-1">
      {refs.map((ref) => (
        <span key={ref} className={`rounded-md px-1.5 py-0.5 font-mono text-[10.5px] font-semibold ring-1 ring-inset ${style}`}>
          [{ref}]
        </span>
      ))}
    </span>
  );
}

function ClaimCard({ claim, index }: { claim: FactCheckClaim; index: number }) {
  const meta = CLAIM_STATUS_META[claim.status] ?? CLAIM_STATUS_META.PARTIALLY_SUPPORTED;
  const Icon = STATUS_ICONS[claim.status] ?? HelpCircle;
  return (
    <article className="card relative overflow-hidden p-4 sm:p-5">
      <span className={`absolute inset-y-0 left-0 w-1 ${meta.bar}`} />
      <div className="pl-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-md bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-slate-400">
            {claim.id || `C${index + 1}`}
          </span>
          <Pill className={meta.badge}>
            <Icon className="h-3 w-3" /> {meta.label}
          </Pill>
          {claim.section ? <span className="text-[11px] text-slate-500">in “{truncate(claim.section, 46)}”</span> : null}
          {claim.issue_type && claim.issue_type !== 'none' ? (
            <span className="ml-auto rounded-md bg-white/[0.04] px-2 py-0.5 text-[10.5px] text-slate-400 ring-1 ring-inset ring-white/10">
              {claim.issue_type.replace(/_/g, ' ')}
            </span>
          ) : null}
        </div>

        <p className="mt-3 text-[14.5px] font-medium leading-relaxed text-slate-100">{claim.claim}</p>

        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-slate-500">
          <span className="inline-flex items-center gap-1.5">
            <Link2 className="h-3 w-3" /> Cited: <RefChips refs={claim.cited_source_refs} tone={claim.cited_source_refs.length ? 'slate' : 'amber'} />
          </span>
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-3 w-3" /> Supporting in corpus: <RefChips refs={claim.supporting_source_refs} tone="emerald" />
          </span>
        </div>

        {claim.explanation ? (
          <p className="mt-3 rounded-xl border border-white/[0.06] bg-white/[0.025] px-3.5 py-2.5 text-[13px] leading-relaxed text-slate-300">
            <span className="font-semibold text-slate-200">Verification note: </span>
            {claim.explanation}
          </p>
        ) : null}

        {claim.suggested_fix ? (
          <div className="mt-2.5 flex items-start gap-2 rounded-xl border border-violet-400/15 bg-violet-500/[0.05] px-3.5 py-2.5 text-[12.5px] leading-relaxed text-violet-100/85">
            <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-300" />
            <span>
              <span className="font-semibold text-violet-100">Suggested fix: </span>
              {claim.suggested_fix}
            </span>
          </div>
        ) : null}
      </div>
    </article>
  );
}

function ReportSummaryBanner({ report, run }: { report: FactCheckReport; run: ReturnType<typeof useRunOutlet>['run'] }) {
  if (report.approved) {
    return (
      <div className="flex items-start gap-3 rounded-2xl border border-emerald-400/25 bg-emerald-500/[0.07] p-4 sm:p-5">
        <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-300" />
        <div>
          <p className="text-sm font-semibold text-emerald-100">
            {report.overall_status === 'verified' ? 'Fact-check passed' : 'Fact-check passed with caveats'}
          </p>
          <p className="mt-1 text-[13px] leading-relaxed text-emerald-100/80">{report.summary}</p>
          {report.partially_supported > 0 ? (
            <p className="mt-1.5 text-xs leading-relaxed text-emerald-200/70">
              {report.partially_supported} claim{report.partially_supported === 1 ? ' is' : 's are'} only partially supported;
              the article keeps hedged wording for {report.partially_supported === 1 ? 'it' : 'them'}.
            </p>
          ) : null}
        </div>
      </div>
    );
  }
  const atMax = run.revision_count >= run.max_revisions;
  return (
    <div className="rounded-2xl border border-amber-400/30 bg-amber-500/[0.07] p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-amber-100">
            {atMax ? `Fact-check did not pass — maximum revisions (${run.max_revisions}) reached` : 'Fact-check did not pass'}
          </p>
          <p className="mt-1 text-[13px] leading-relaxed text-amber-100/80">{report.summary}</p>
          {atMax ? (
            <p className="mt-1.5 text-xs leading-relaxed text-amber-200/70">
              The pipeline continued to editing and human review, but this article is stored and displayed as{' '}
              <span className="font-semibold text-amber-100">unverified</span>. It is never automatically marked as fact-checked.
            </p>
          ) : null}
          {report.revision_instructions.length > 0 ? (
            <div className="mt-3 rounded-xl border border-amber-400/20 bg-ink-950/30 p-3.5">
              <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-amber-200/80">
                <ListChecks className="h-3.5 w-3.5" /> Revision instructions sent to the Writer
              </p>
              <ul className="mt-2 space-y-1.5">
                {report.revision_instructions.map((instruction, idx) => (
                  <li key={idx} className="flex gap-2 text-[12.5px] leading-relaxed text-amber-50/85">
                    <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-amber-300" />
                    <span>{instruction}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default function FactCheckPage() {
  const { run } = useRunOutlet();
  const [data, setData] = useState<FactCheckResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<FilterValue>('ALL');

  const load = useCallback(async () => {
    try {
      const result = await api.getFactCheck(run.run_id);
      setData(result);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [run.run_id]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load, run.updated_at]);

  const latest = data?.latest ?? null;
  const filteredClaims = useMemo(() => {
    if (!latest) return [];
    if (filter === 'ALL') return latest.claims;
    if (filter === 'ATTENTION') return latest.claims.filter((c) => c.status !== 'VERIFIED');
    return latest.claims.filter((c) => c.status === filter);
  }, [latest, filter]);

  if (loading && !data) {
    return (
      <div className="space-y-5">
        <div className="skeleton h-8 w-64" />
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="card h-24 p-4"><div className="skeleton h-full w-full" /></div>
          ))}
        </div>
        <div className="card h-28 p-5"><div className="skeleton h-full w-full" /></div>
        {[0, 1].map((i) => (
          <div key={i} className="card h-36 p-5"><div className="skeleton h-full w-full" /></div>
        ))}
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="card p-8 text-center">
        <AlertTriangle className="mx-auto h-6 w-6 text-rose-300" />
        <p className="mt-2 text-sm text-slate-300">{error}</p>
        <button type="button" className="btn-secondary mt-4" onClick={() => void load()}>
          <RefreshCw className="h-4 w-4" /> Try again
        </button>
      </div>
    );
  }

  if (!latest) {
    const inProgress = run.status === 'queued' || run.status === 'running';
    return (
      <div className="card mx-auto max-w-2xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/10 ring-1 ring-inset ring-indigo-400/25">
          {inProgress ? <Loader2 className="h-5 w-5 animate-spin text-indigo-300" /> : <ShieldCheck className="h-5 w-5 text-indigo-300" />}
        </div>
        <h2 className="mt-4 text-lg font-bold text-white">
          {inProgress ? 'Fact-checking has not started yet' : 'No fact-check report available'}
        </h2>
        <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-400">
          {inProgress
            ? 'Once the Writer produces a draft, the Fact-checker extracts its factual claims and verifies each one against the retrieved sources.'
            : run.status === 'failed'
              ? run.error_message ?? 'The run stopped before the Fact-checker could verify a draft.'
              : 'No verification report was recorded for this run.'}
        </p>
        <Link to={`/runs/${run.run_id}`} className="btn-secondary mt-5">
          View pipeline
        </Link>
      </div>
    );
  }

  const meta = factCheckStatusMeta(latest.overall_status);
  const needsAttentionCount = latest.claims.filter((c) => c.status !== 'VERIFIED').length;

  const statCards = [
    { label: 'Claims checked', value: latest.total_claims, icon: ListChecks, tone: 'text-slate-200 bg-white/[0.05] ring-white/10' },
    { label: 'Verified', value: latest.verified, icon: CheckCircle2, tone: 'text-emerald-300 bg-emerald-500/10 ring-emerald-400/20' },
    { label: 'Partially supported', value: latest.partially_supported, icon: AlertCircle, tone: 'text-sky-300 bg-sky-500/10 ring-sky-400/20' },
    { label: 'Unsupported', value: latest.unsupported, icon: AlertTriangle, tone: 'text-amber-300 bg-amber-500/10 ring-amber-400/20' },
    { label: 'Contradicted', value: latest.contradicted, icon: XCircle, tone: 'text-rose-300 bg-rose-500/10 ring-rose-400/20' },
    { label: 'Citation issues', value: latest.citation_issues.length, icon: Link2, tone: 'text-orange-300 bg-orange-500/10 ring-orange-400/20' },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-indigo-300">Verification</p>
          <h2 className="mt-1.5 text-xl font-extrabold tracking-tight text-white sm:text-2xl">Fact-check report</h2>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Pill className={meta.badge}>
              <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} /> {meta.label}
            </Pill>
            <span>
              Latest pass: draft v{latest.draft_version} · {formatDateTime(latest.checked_at)}
            </span>
            <span>· {data?.history.length ?? 1} verification pass{(data?.history.length ?? 1) === 1 ? '' : 'es'}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to={`/runs/${run.run_id}/article`} className="btn-secondary">
            <FileText className="h-4 w-4" /> View article
          </Link>
          {run.status === 'awaiting_approval' ? (
            <Link to={`/runs/${run.run_id}/approval`} className="btn-primary">
              Review &amp; Approve <ArrowRight className="h-4 w-4" />
            </Link>
          ) : null}
        </div>
      </div>

      <ReportSummaryBanner report={latest} run={run} />

      <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        {statCards.map((card) => (
          <div key={card.label} className="card p-3.5 sm:p-4">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[10.5px] font-semibold uppercase tracking-[0.12em] text-slate-500">{card.label}</p>
              <span className={`flex h-6 w-6 items-center justify-center rounded-lg ring-1 ring-inset ${card.tone}`}>
                <card.icon className="h-3.5 w-3.5" />
              </span>
            </div>
            <p className={`mt-2 font-mono text-2xl font-bold ${card.value > 0 && card.label !== 'Claims checked' ? card.tone.split(' ')[0] : 'text-white'}`}>
              {card.value}
            </p>
          </div>
        ))}
      </section>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-5">
          {/* Claims */}
          <section>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="text-base font-bold text-white">Verified claims</h3>
                <p className="mt-0.5 text-xs text-slate-500">
                  Each factual claim is matched against the cited source(s) in the research corpus.
                </p>
              </div>
            </div>
            <div className="no-scrollbar mt-3 flex gap-1.5 overflow-x-auto pb-1">
              {FILTERS.map((f) => {
                const count =
                  f.value === 'ALL'
                    ? latest.claims.length
                    : f.value === 'ATTENTION'
                      ? needsAttentionCount
                      : latest.claims.filter((c) => c.status === f.value).length;
                const active = filter === f.value;
                return (
                  <button
                    key={f.value}
                    type="button"
                    onClick={() => setFilter(f.value)}
                    className={`shrink-0 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                      active
                        ? 'border-indigo-400/40 bg-indigo-500/15 text-indigo-100'
                        : 'border-white/[0.07] bg-white/[0.02] text-slate-400 hover:border-white/15 hover:text-slate-200'
                    }`}
                  >
                    {f.label} <span className="ml-1 font-mono text-[10.5px] opacity-70">{count}</span>
                  </button>
                );
              })}
            </div>
            <div className="mt-3 space-y-3">
              {filteredClaims.length === 0 ? (
                <div className="card p-6 text-center text-sm text-slate-500">
                  {latest.claims.length === 0
                    ? 'The Fact-checker did not extract any factual claims from this draft.'
                    : 'No claims match this filter.'}
                </div>
              ) : (
                filteredClaims.map((claim, idx) => <ClaimCard key={claim.id || idx} claim={claim} index={idx} />)
              )}
            </div>
          </section>

          {/* Citation issues */}
          <section>
            <div className="flex items-center gap-2">
              <Link2 className="h-4 w-4 text-orange-300" />
              <h3 className="text-base font-bold text-white">Citation problems</h3>
              <span className="rounded-md bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10.5px] text-slate-400">
                {latest.citation_issues.length}
              </span>
            </div>
            {latest.invalid_citations.length > 0 ? (
              <p className="mt-2 rounded-lg border border-rose-400/20 bg-rose-500/[0.06] px-3 py-2 text-xs text-rose-200">
                Citation numbers not present in the research corpus: {latest.invalid_citations.map((n) => `[${n}]`).join(', ')}
              </p>
            ) : null}
            <div className="mt-3 space-y-3">
              {latest.citation_issues.length === 0 ? (
                <div className="card flex items-center gap-3 border-emerald-400/15 bg-emerald-500/[0.04] p-4">
                  <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-300" />
                  <div>
                    <p className="text-sm font-semibold text-emerald-100">No citation problems found</p>
                    <p className="mt-0.5 text-xs text-slate-400">
                      Every cited claim maps to a source that exists in the corpus, and the Fact-checker flagged no missing or mismatched citations.
                    </p>
                  </div>
                </div>
              ) : (
                latest.citation_issues.map((issue, idx) => (
                  <div key={idx} className="card border-orange-400/20 p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-md bg-orange-500/10 px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-orange-300 ring-1 ring-inset ring-orange-400/20">
                        {issue.issue_type.replace(/_/g, ' ')}
                      </span>
                      {issue.claim_id ? <span className="font-mono text-[10.5px] text-slate-500">{issue.claim_id}</span> : null}
                      <RefChips refs={issue.cited_source_refs} tone="amber" />
                    </div>
                    {issue.claim ? <p className="mt-2 text-[13.5px] font-medium leading-relaxed text-slate-200">{issue.claim}</p> : null}
                    <p className="mt-1.5 text-[13px] leading-relaxed text-slate-400">{issue.details}</p>
                    {issue.suggested_fix ? (
                      <p className="mt-2 rounded-lg border border-violet-400/15 bg-violet-500/[0.05] px-3 py-2 text-[12.5px] leading-relaxed text-violet-100/85">
                        <span className="font-semibold text-violet-100">Suggested fix: </span>
                        {issue.suggested_fix}
                      </p>
                    ) : null}
                  </div>
                ))
              )}
            </div>
          </section>
        </div>

        {/* History sidebar */}
        <aside className="space-y-4">
          <section className="card p-4">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-300" />
              <h3 className="text-sm font-bold text-white">Verification passes</h3>
            </div>
            <ol className="mt-3 space-y-2.5">
              {[...(data?.history ?? [])].reverse().map((pass, idx) => {
                const passMeta = factCheckStatusMeta(pass.overall_status);
                const isLatest = idx === 0;
                return (
                  <li
                    key={`${pass.draft_version}-${pass.checked_at}-${idx}`}
                    className={`rounded-xl border p-3 ${isLatest ? 'border-indigo-400/25 bg-indigo-500/[0.05]' : 'border-white/[0.06] bg-white/[0.02]'}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs font-semibold text-slate-200">
                        Draft v{pass.draft_version} {isLatest ? <span className="ml-1 text-[10px] font-medium uppercase tracking-wide text-indigo-300">latest</span> : null}
                      </p>
                      <Pill className={passMeta.badge}>{pass.approved ? (pass.overall_status === 'verified' ? 'Approved' : 'Caveats') : 'Rejected'}</Pill>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-slate-400">
                      <span className="text-emerald-300">{pass.verified} verified</span>
                      <span className="text-sky-300">{pass.partially_supported} partial</span>
                      <span className="text-amber-300">{pass.unsupported} unsupported</span>
                      <span className="text-rose-300">{pass.contradicted} contradicted</span>
                    </div>
                    <p className="mt-1.5 text-[10.5px] text-slate-500">
                      {pass.total_claims} claims · {pass.citation_issues.length} citation issue{pass.citation_issues.length === 1 ? '' : 's'} · {formatDateTime(pass.checked_at)}
                    </p>
                  </li>
                );
              })}
            </ol>
          </section>

          <section className="card p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <GitBranch className="h-4 w-4 text-violet-300" />
                <h3 className="text-sm font-bold text-white">Revision history</h3>
              </div>
              <span className="font-mono text-[10.5px] text-slate-500">
                {data?.total_revisions ?? 0}/{data?.max_revisions ?? run.max_revisions} auto
              </span>
            </div>
            <ol className="relative mt-3 space-y-3 border-l border-white/[0.08] pl-4">
              {(data?.revision_history ?? []).map((draft) => (
                <li key={draft.version} className="relative">
                  <span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-violet-400 ring-4 ring-ink-850" />
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-xs font-semibold text-slate-200">Draft v{draft.version}</p>
                    <span
                      className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${
                        draft.revision_reason === 'fact_check'
                          ? 'bg-amber-500/10 text-amber-300 ring-amber-400/20'
                          : draft.revision_reason === 'human_feedback'
                            ? 'bg-violet-500/10 text-violet-300 ring-violet-400/20'
                            : 'bg-white/[0.05] text-slate-400 ring-white/10'
                      }`}
                    >
                      {revisionReasonLabel(draft.revision_reason)}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {formatNumber(draft.word_count)} words · {formatDateTime(draft.created_at)}
                  </p>
                  {draft.feedback ? (
                    <p className="mt-1.5 rounded-lg border border-white/[0.06] bg-white/[0.025] px-2.5 py-2 text-[11.5px] leading-relaxed text-slate-400">
                      {truncate(draft.feedback, 190)}
                    </p>
                  ) : null}
                </li>
              ))}
              {(data?.revision_history ?? []).length === 0 ? (
                <li className="text-xs text-slate-500">No drafts recorded yet.</li>
              ) : null}
            </ol>

            {(data?.approvals ?? []).length > 0 ? (
              <div className="mt-4 border-t border-white/[0.06] pt-3.5">
                <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Human decisions</p>
                <ul className="mt-2 space-y-2">
                  {data?.approvals.map((approval, idx) => (
                    <li key={idx} className="flex items-start gap-2 text-[11.5px] leading-relaxed text-slate-400">
                      {approval.decision === 'approved' ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" />
                      ) : (
                        <Repeat2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
                      )}
                      <div>
                        <span className="font-medium text-slate-200">
                          {approval.decision === 'approved' ? 'Approved' : 'Changes requested'}
                        </span>{' '}
                        · {formatDateTime(approval.created_at)}
                        {approval.feedback ? <p className="mt-0.5 text-slate-500">“{truncate(approval.feedback, 150)}”</p> : null}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div className="mt-4 flex items-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-[11px] text-slate-500">
              <Clock className="h-3.5 w-3.5" /> Max automatic revisions: {data?.max_revisions ?? run.max_revisions} · human cycles: {run.human_revision_count}/{run.max_human_revisions}
            </div>
          </section>

          <section className="card p-4">
            <div className="flex items-center gap-2">
              <UserCheck className="h-4 w-4 text-violet-300" />
              <h3 className="text-sm font-bold text-white">Final verification status</h3>
            </div>
            <div className="mt-3 space-y-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Run record</span>
                <span className="font-medium text-slate-200">fact-checked: {run.fact_check_status ? 'yes' : 'no'}</span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Approved by fact-checker</span>
                <span className={run.fact_check_approved ? 'font-semibold text-emerald-300' : 'font-semibold text-amber-300'}>
                  {run.fact_check_approved === true ? 'Yes' : run.fact_check_approved === false ? 'No' : 'Not yet'}
                </span>
              </div>
            </div>
            {run.fact_check_approved === false ? (
              <p className="mt-3 rounded-lg border border-amber-400/20 bg-amber-500/[0.06] px-3 py-2 text-[11.5px] leading-relaxed text-amber-200/85">
                This run is explicitly marked <span className="font-semibold">unverified</span>
                {run.status === 'approved' ? ', even though a human reviewer chose to approve it.' : '. Approval will not change this verification result.'}
              </p>
            ) : null}
          </section>
        </aside>
      </div>
    </div>
  );
}
