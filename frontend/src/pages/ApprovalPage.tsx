import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Download,
  FilePlus2,
  FileText,
  Loader2,
  Lock,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from 'lucide-react';
import { api, errorMessage } from '../services/api';
import { useRunOutlet } from '../hooks/useRunOutlet';
import { useToast } from '../components/Toast';
import { MarkdownArticle } from '../components/MarkdownArticle';
import { FactCheckStatusBadge } from '../components/StatusBadge';
import {
  CLAIM_STATUS_META,
  formatDateTime,
  formatNumber,
  stageLabel,
  truncate,
} from '../lib/format';
import type { ArticleResponse, FactCheckResponse } from '../types';

const MAX_FEEDBACK = 3000;

export default function ApprovalPage() {
  const { run, reloadRun } = useRunOutlet();
  const navigate = useNavigate();
  const toast = useToast();
  const [article, setArticle] = useState<ArticleResponse | null>(null);
  const [fc, setFc] = useState<FactCheckResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState('');
  const [acknowledged, setAcknowledged] = useState(false);
  const [approving, setApproving] = useState(false);
  const [requesting, setRequesting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const factCheck = await api.getFactCheck(run.run_id);
      setFc(factCheck);
      try {
        const articleData = await api.getArticle(run.run_id);
        setArticle(articleData);
        setLoadError(null);
      } catch (err) {
        const status = (err as { status?: number })?.status;
        if (status === 404) {
          setArticle(null);
          setLoadError(null);
        } else {
          setLoadError(errorMessage(err));
        }
      }
    } catch (err) {
      setLoadError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [run.run_id]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load, run.updated_at, run.status]);

  async function handleApprove() {
    if (approving || requesting) return;
    setApproving(true);
    setActionError(null);
    try {
      const response = await api.approve(run.run_id, acknowledged);
      toast.success(response.message || 'Article approved and finalized.');
      await Promise.all([reloadRun(true), load()]);
    } catch (err) {
      setActionError(errorMessage(err));
      await reloadRun(true);
    } finally {
      setApproving(false);
    }
  }

  async function handleRequestChanges() {
    const trimmed = feedback.trim();
    if (trimmed.length < 5 || requesting || approving) return;
    setRequesting(true);
    setActionError(null);
    try {
      const response = await api.requestChanges(run.run_id, trimmed);
      toast.info(response.message || 'Feedback sent. The Writer is revising the article.');
      await reloadRun(true);
      navigate(`/runs/${run.run_id}`);
    } catch (err) {
      setActionError(errorMessage(err));
      setRequesting(false);
      await reloadRun(true);
    }
  }

  // -------------------------------------------------------------- non-gate states
  if (run.status === 'approved') {
    const unverified = run.fact_check_approved === false;
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <div className="card relative overflow-hidden p-6 text-center sm:p-10">
          <div className="pointer-events-none absolute -top-24 left-1/2 h-56 w-56 -translate-x-1/2 rounded-full bg-emerald-500/15 blur-3xl" />
          <div className="relative">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-500/25 to-teal-500/15 ring-1 ring-inset ring-emerald-400/30">
              <CheckCircle2 className="h-7 w-7 text-emerald-300" />
            </div>
            <p className="mt-5 text-[11px] font-semibold uppercase tracking-[0.16em] text-emerald-300">Human approval complete</p>
            <h2 className="mt-1.5 text-2xl font-extrabold tracking-tight text-white">Article approved</h2>
            <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-slate-400">
              A human reviewer approved this article{run.approved_at ? ` on ${formatDateTime(run.approved_at)}` : ''}. Its
              internal status is now <span className="font-semibold text-emerald-300">Approved</span> and the Markdown is
              locked. DevDigest does not publish to any external service.
            </p>

            {run.article_title ? (
              <div className="mx-auto mt-5 max-w-xl rounded-2xl border border-white/[0.07] bg-ink-900/50 p-4 text-left">
                <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Approved article</p>
                <p className="mt-1.5 text-[15px] font-semibold leading-snug text-white">{run.article_title}</p>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <FactCheckStatusBadge status={run.fact_check_status} approved={run.fact_check_approved} />
                  <span>{formatNumber(run.word_count)} words</span>
                  <span>· {run.source_count} sources</span>
                  <span>· draft v{run.revision_count + 1}</span>
                </div>
              </div>
            ) : null}

            {unverified ? (
              <div className="mx-auto mt-4 flex max-w-xl items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-500/[0.07] p-3.5 text-left text-xs leading-relaxed text-amber-100/85">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
                <span>
                  The automated fact-check did <span className="font-semibold">not</span> pass for this article. It was
                  approved by a human reviewer and remains recorded as <span className="font-semibold">unverified</span>.
                </span>
              </div>
            ) : null}

            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Link to={`/runs/${run.run_id}/article`} className="btn-primary">
                <FileText className="h-4 w-4" /> View article
              </Link>
              <a href={api.exportUrl(run.run_id)} download className="btn-secondary">
                <Download className="h-4 w-4" /> Download .md
              </a>
              <Link to="/new" className="btn-secondary">
                <FilePlus2 className="h-4 w-4" /> New research
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (run.status === 'failed') {
    return (
      <div className="card mx-auto max-w-2xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-500/10 ring-1 ring-inset ring-rose-400/25">
          <AlertTriangle className="h-5 w-5 text-rose-300" />
        </div>
        <h2 className="mt-4 text-lg font-bold text-white">This run failed before approval</h2>
        <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-400">
          {run.error_message ?? 'The pipeline stopped before an article could be approved.'}
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-3">
          <Link to={`/runs/${run.run_id}`} className="btn-secondary">
            Inspect pipeline
          </Link>
          <Link to="/new" className="btn-primary">
            Start a new run
          </Link>
        </div>
      </div>
    );
  }

  if (run.status === 'queued' || run.status === 'running') {
    return (
      <div className="mx-auto max-w-2xl">
        <div className="card p-8 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-sky-500/10 ring-1 ring-inset ring-sky-400/25">
            <Loader2 className="h-5 w-5 animate-spin text-sky-300" />
          </div>
          <h2 className="mt-4 text-lg font-bold text-white">
            {run.human_revision_count > 0 ? 'Revising the article from your feedback' : 'The article is not ready for approval yet'}
          </h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-400">
            {run.human_revision_count > 0
              ? 'The Writer is applying reviewer feedback. The revised draft will be fact-checked, edited, given SEO metadata and returned to this approval gate.'
              : 'Approval unlocks automatically when the pipeline pauses at the human approval gate. Follow progress on the pipeline tab.'}
          </p>
          <div className="mx-auto mt-5 max-w-md">
            <div className="mb-1.5 flex items-center justify-between text-xs text-slate-500">
              <span>{stageLabel(run.current_stage)}</span>
              <span className="font-mono">{run.progress_percent}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-white/[0.06]">
              <div className="h-full rounded-full bg-gradient-to-r from-electric-400 to-accent-400 transition-all duration-700" style={{ width: `${run.progress_percent}%` }} />
            </div>
          </div>
          <Link to={`/runs/${run.run_id}`} className="btn-secondary mt-6">
            Follow live pipeline <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      </div>
    );
  }

  // -------------------------------------------------------------- awaiting approval
  if (loading && !article) {
    return (
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="card h-96 p-6"><div className="skeleton h-full w-full" /></div>
        <div className="card h-96 p-6"><div className="skeleton h-full w-full" /></div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="card mx-auto max-w-xl p-8 text-center">
        <AlertTriangle className="mx-auto h-6 w-6 text-rose-300" />
        <p className="mt-2 text-sm text-slate-400">{loadError}</p>
        <button type="button" className="btn-secondary mt-4" onClick={() => void load()}>
          <RefreshCw className="h-4 w-4" /> Retry
        </button>
      </div>
    );
  }

  const report = fc?.latest ?? null;
  const approvedByFactCheck = report ? report.approved : run.fact_check_approved === true;
  const factCheckStale = article?.fact_check_summary
    ? !article.fact_check_summary.checked_draft_matches_article
    : false;
  // A human-edited article (or a report for a different draft) has not been verified
  // and must be explicitly acknowledged before approval, just like a failed fact-check.
  const unverified = !approvedByFactCheck || factCheckStale;
  const nonVerifiedClaims = report ? report.claims.filter((c) => c.status !== 'VERIFIED') : [];
  const pendingIssues = report
    ? [
        ...report.citation_issues.map((ci) => `[${ci.issue_type.replace(/_/g, ' ')}] ${ci.details}`),
        ...nonVerifiedClaims.map((c) => `[${CLAIM_STATUS_META[c.status]?.label ?? c.status}] ${c.claim}${c.suggested_fix ? ` — ${c.suggested_fix}` : ''}`),
      ]
    : run.pending_approval?.unresolved_issues ?? [];
  const maxHumanReached = run.human_revision_count >= run.max_human_revisions;
  const canApprove = !!article && !approving && !requesting && (!unverified || acknowledged);
  const canRequest = feedback.trim().length >= 5 && !requesting && !approving && !maxHumanReached;

  return (
    <div className="space-y-5">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-violet-300">Human-in-the-loop gate</p>
        <h2 className="mt-1.5 text-xl font-extrabold tracking-tight text-white sm:text-2xl">Your approval is required</h2>
        <p className="mt-1.5 max-w-3xl text-sm leading-relaxed text-slate-400">
          The LangGraph pipeline is paused with <code className="kbd">interrupt()</code>. Review the article, verification
          results and unresolved issues. Approve to finalize it as <span className="font-medium text-slate-200">Approved</span>,
          or send concrete feedback back to the Writer. Nothing is published automatically.
        </p>
      </div>

      {/* Verification banner */}
      {unverified ? (
        <div className="rounded-2xl border border-amber-400/30 bg-amber-500/[0.07] p-4 sm:p-5">
          <div className="flex items-start gap-3">
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold text-amber-100">Automated fact-check did not pass</p>
                <FactCheckStatusBadge status={run.fact_check_status} approved={run.fact_check_approved} />
              </div>
              <p className="mt-1 text-[13px] leading-relaxed text-amber-100/80">
                {report?.summary ??
                  'The Fact-checker did not approve the latest draft. The article remains unverified in DevDigest; approval by a human will not change its verification status.'}
              </p>
              {run.revision_count >= run.max_revisions ? (
                <p className="mt-1.5 text-xs leading-relaxed text-amber-200/70">
                  Maximum automatic revisions ({run.max_revisions}) reached. You can request another human-directed
                  revision, approve explicitly with the acknowledgment below, or start a new research run.
                </p>
              ) : null}
            </div>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-3 rounded-2xl border border-emerald-400/25 bg-emerald-500/[0.06] p-4 sm:flex-row sm:items-start sm:justify-between sm:p-5">
          <div className="flex items-start gap-3">
            <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-300" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold text-emerald-100">
                  {report?.overall_status === 'verified_with_caveats' ? 'Automated fact-check passed with caveats' : 'Automated fact-check passed'}
                </p>
                <FactCheckStatusBadge status={run.fact_check_status} approved={run.fact_check_approved} />
              </div>
              <p className="mt-1 text-[13px] leading-relaxed text-emerald-100/80">
                {report
                  ? `${report.verified} of ${report.total_claims} claims fully verified${report.partially_supported ? `, ${report.partially_supported} partially supported` : ''}${report.citation_issues.length ? `, ${report.citation_issues.length} citation issues` : ', no citation issues'}.`
                  : 'The run record reports that fact-checking passed.'}
              </p>
            </div>
          </div>
          <Link to={`/runs/${run.run_id}/fact-check`} className="btn-secondary shrink-0 text-xs">
            Open fact-check report
          </Link>
        </div>
      )}

      {actionError ? (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-400/25 bg-rose-500/[0.08] p-3.5 text-sm text-rose-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
          <span>{actionError}</span>
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        {/* Review column */}
        <div className="min-w-0 space-y-4">
          <section className="card overflow-hidden">
            <div className="border-b border-white/[0.06] bg-gradient-to-r from-white/[0.025] to-transparent p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Article under review</p>
                  <h3 className="mt-1.5 text-balance text-xl font-bold leading-snug tracking-tight text-white">
                    {article?.title ?? run.article_title ?? 'Untitled article'}
                  </h3>
                  <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                    <span className="chip">{article ? formatNumber(article.word_count) : formatNumber(run.word_count)} words</span>
                    <span className="chip">Draft v{article?.draft_version ?? run.revision_count + 1}</span>
                    <span className="chip">{run.source_count} sources</span>
                    {article?.is_human_edited ? (
                      <span className="rounded-full bg-sky-500/10 px-2.5 py-1 text-[11px] font-semibold text-sky-300 ring-1 ring-inset ring-sky-400/25">
                        Human-edited
                      </span>
                    ) : null}
                    <span className="chip">Auto revisions {run.revision_count}/{run.max_revisions}</span>
                    <span className="chip">Human cycles {run.human_revision_count}/{run.max_human_revisions}</span>
                  </div>
                </div>
                {article ? (
                  <Link to={`/runs/${run.run_id}/article`} className="btn-secondary shrink-0 text-xs">
                    <FileText className="h-3.5 w-3.5" /> Open full article
                  </Link>
                ) : null}
              </div>
            </div>

            {article?.is_human_edited ? (
              <div className="mx-5 mt-4 flex items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-500/[0.07] p-3.5 text-xs leading-relaxed text-amber-100/85">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
                <span>
                  This Markdown was edited manually after the automated fact-check ran
                  {report ? ` on draft v${report.draft_version}` : ''}. The Fact-checker has not verified your changes —
                  review them closely before approving.
                </span>
              </div>
            ) : null}

            {article ? (
              <div className="max-h-[440px] overflow-y-auto p-5 sm:p-6">
                <MarkdownArticle markdown={article.markdown} />
              </div>
            ) : (
              <div className="p-6 text-sm text-slate-500">Load the article to review its content before approving.</div>
            )}

            {article ? (
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] bg-ink-900/40 px-5 py-3 text-[11px] text-slate-500">
                <span>Preview scrolled to the top of the article. Open the full article for the table of contents, SEO metadata and editing.</span>
                <Link to={`/runs/${run.run_id}/article`} className="font-medium text-indigo-300 hover:text-indigo-200">
                  Full article view
                </Link>
              </div>
            ) : null}
          </section>

          {report ? (
            <section className="card p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-indigo-300" />
                  <h3 className="text-sm font-bold text-white">Fact-check at a glance</h3>
                </div>
                <Link to={`/runs/${run.run_id}/fact-check`} className="text-xs font-medium text-indigo-300 hover:text-indigo-200">
                  Full report &amp; revision history
                </Link>
              </div>
              <div className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-5">
                <div className="rounded-xl bg-emerald-500/[0.07] px-3 py-2.5 ring-1 ring-inset ring-emerald-400/15">
                  <p className="font-mono text-lg font-bold text-emerald-300">{report.verified}</p>
                  <p className="text-[10.5px] text-slate-400">Verified</p>
                </div>
                <div className="rounded-xl bg-sky-500/[0.07] px-3 py-2.5 ring-1 ring-inset ring-sky-400/15">
                  <p className="font-mono text-lg font-bold text-sky-300">{report.partially_supported}</p>
                  <p className="text-[10.5px] text-slate-400">Partially supported</p>
                </div>
                <div className="rounded-xl bg-amber-500/[0.07] px-3 py-2.5 ring-1 ring-inset ring-amber-400/15">
                  <p className="font-mono text-lg font-bold text-amber-300">{report.unsupported}</p>
                  <p className="text-[10.5px] text-slate-400">Unsupported</p>
                </div>
                <div className="rounded-xl bg-rose-500/[0.07] px-3 py-2.5 ring-1 ring-inset ring-rose-400/15">
                  <p className="font-mono text-lg font-bold text-rose-300">{report.contradicted}</p>
                  <p className="text-[10.5px] text-slate-400">Contradicted</p>
                </div>
                <div className="rounded-xl bg-orange-500/[0.07] px-3 py-2.5 ring-1 ring-inset ring-orange-400/15">
                  <p className="font-mono text-lg font-bold text-orange-300">{report.citation_issues.length}</p>
                  <p className="text-[10.5px] text-slate-400">Citation issues</p>
                </div>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-slate-500">
                Checked draft v{report.draft_version} on {formatDateTime(report.checked_at)} · {report.total_claims} factual claims extracted.
              </p>
            </section>
          ) : null}

          {pendingIssues.length > 0 ? (
            <section className={`card p-5 ${unverified ? 'border-amber-400/20' : ''}`}>
              <h3 className="text-sm font-bold text-white">
                {unverified ? 'Unresolved issues you should review' : 'Verified caveats'}
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                {unverified
                  ? 'These issues were flagged by the Fact-checker and may still be present in the article.'
                  : 'These claims are supported with caveats; the article should keep its hedged wording.'}
              </p>
              <ul className="mt-3 space-y-2">
                {pendingIssues.slice(0, 10).map((issue, idx) => (
                  <li key={idx} className="flex gap-2.5 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2.5 text-[12.5px] leading-relaxed text-slate-300">
                    <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${unverified ? 'bg-amber-400' : 'bg-sky-400'}`} />
                    <span>{truncate(issue, 360)}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : !unverified && report ? (
            <div className="card flex items-center gap-3 border-emerald-400/15 bg-emerald-500/[0.03] p-4">
              <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-300" />
              <p className="text-[13px] text-slate-300">
                No unresolved fact-check issues. All extracted claims are fully supported by cited sources.
              </p>
            </div>
          ) : null}
        </div>

        {/* Decision column */}
        <aside className="space-y-4">
          <section className="card overflow-hidden">
            <div className="border-b border-white/[0.06] bg-gradient-to-r from-violet-500/[0.1] to-indigo-500/[0.04] px-5 py-4">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-violet-200">
                <UserCheck className="h-4 w-4" /> Decision
              </div>
              <h3 className="mt-1.5 text-lg font-bold text-white">Approve or request changes</h3>
              <p className="mt-1 text-xs leading-relaxed text-slate-400">
                Your decision resumes the paused LangGraph run. Approval is final and locks the article.
              </p>
            </div>

            <div className="space-y-5 p-5">
              {/* Approve */}
              <div>
                <div className="flex items-start gap-2.5">
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-300 ring-1 ring-inset ring-emerald-400/20">
                    <CheckCircle2 className="h-4 w-4" />
                  </span>
                  <div>
                    <p className="text-sm font-semibold text-white">Approve article</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
                      Marks the article as Approved, locks editing and emits the final event.
                      {unverified ? ' The fact-check status stays unverified.' : ''}
                    </p>
                  </div>
                </div>

                {unverified ? (
                  <label className="mt-3 flex cursor-pointer items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-500/[0.07] p-3 text-xs leading-relaxed text-amber-100/90">
                    <input
                      type="checkbox"
                      checked={acknowledged}
                      onChange={(e) => setAcknowledged(e.target.checked)}
                      className="mt-0.5 h-4 w-4 shrink-0 rounded border-amber-300/40 bg-ink-900 accent-amber-400"
                    />
                    <span>
                      {factCheckStale ? (
                        <>
                          I understand this article was edited after the fact-check ran and the changes were not
                          re-verified. It remains{' '}
                          <span className="font-semibold">unverified</span>. I still approve it.
                        </>
                      ) : (
                        <>
                          I have reviewed the unresolved fact-check issues and understand this article remains{' '}
                          <span className="font-semibold">unverified</span>. I still approve it.
                        </>
                      )}
                    </span>
                  </label>
                ) : null}

                <button
                  type="button"
                  className="btn-success mt-3 w-full py-3"
                  onClick={() => void handleApprove()}
                  disabled={!canApprove}
                >
                  {approving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                  {approving ? 'Approving…' : 'Approve Article'}
                </button>
                {unverified && !acknowledged ? (
                  <p className="mt-1.5 text-center text-[11px] text-amber-300/75">
                    Tick the acknowledgment above to enable approval.
                  </p>
                ) : null}
              </div>

              <div className="flex items-center gap-3">
                <span className="h-px flex-1 bg-white/[0.07]" />
                <span className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-600">or</span>
                <span className="h-px flex-1 bg-white/[0.07]" />
              </div>

              {/* Request changes */}
              <div>
                <div className="flex items-start gap-2.5">
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-amber-500/10 text-amber-300 ring-1 ring-inset ring-amber-400/20">
                    <Send className="h-3.5 w-3.5" />
                  </span>
                  <div>
                    <label htmlFor="approval-feedback" className="text-sm font-semibold text-white">
                      Request changes
                    </label>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
                      Feedback returns to the Writer. The revised article is fact-checked, edited, given SEO metadata
                      and brought back here for approval.
                    </p>
                  </div>
                </div>
                <textarea
                  id="approval-feedback"
                  value={feedback}
                  onChange={(e) => setFeedback(e.target.value.slice(0, MAX_FEEDBACK))}
                  rows={5}
                  disabled={requesting || approving || maxHumanReached}
                  placeholder="Be specific: what should the Writer add, remove, soften or restructure? Mention citations where relevant."
                  className="input mt-3 resize-y text-[13px] leading-relaxed"
                />
                <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                  <span>Minimum 5 characters</span>
                  <span className="font-mono">{feedback.length}/{MAX_FEEDBACK}</span>
                </div>
                {maxHumanReached ? (
                  <p className="mt-2 rounded-lg border border-amber-400/20 bg-amber-500/[0.06] px-3 py-2 text-[11.5px] leading-relaxed text-amber-200/85">
                    Maximum human revision rounds ({run.max_human_revisions}) reached for this run. Approve the article
                    or start a new research run with a refined topic.
                  </p>
                ) : null}
                <button
                  type="button"
                  className="btn-danger-soft mt-3 w-full py-3"
                  onClick={() => void handleRequestChanges()}
                  disabled={!canRequest}
                >
                  {requesting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                  {requesting ? 'Sending feedback…' : 'Request changes'}
                </button>
              </div>

              <div className="flex items-start gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2.5 text-[11px] leading-relaxed text-slate-500">
                <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" />
                <span>
                  Approval here only changes the internal article status to <span className="font-medium text-slate-300">Approved</span>.
                  No external CMS or publishing service is connected.
                </span>
              </div>
            </div>
          </section>

          <div className="flex items-center gap-2 rounded-xl border border-indigo-400/15 bg-indigo-500/[0.04] px-3.5 py-3 text-[11.5px] leading-relaxed text-indigo-200/70">
            <Sparkles className="h-3.5 w-3.5 shrink-0 text-indigo-300" />
            <span>
              Tip: open the Article tab to edit Markdown, inspect SEO metadata or download the current draft before deciding.
            </span>
          </div>
        </aside>
      </div>
    </div>
  );
}
