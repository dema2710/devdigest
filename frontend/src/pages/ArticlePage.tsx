import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Download,
  ExternalLink,
  Eye,
  FileText,
  List,
  Loader2,
  Lock,
  PencilLine,
  RefreshCw,
  Save,
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import { api, errorMessage } from '../services/api';
import { useRunOutlet } from '../hooks/useRunOutlet';
import { useToast } from '../components/Toast';
import { MarkdownArticle } from '../components/MarkdownArticle';
import { FactCheckStatusBadge, RunStatusBadge } from '../components/StatusBadge';
import { tableOfContents } from '../lib/markdown';
import { formatDateTime, formatNumber, truncate } from '../lib/format';
import type { ArticleResponse } from '../types';

function approxWords(markdown: string): number {
  const body = markdown.split(/^##\s+References\s*$/m)[0] ?? markdown;
  return body
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/\[[^\]]+\]\([^)]*\)/g, ' ')
    .replace(/\[\d+(?:\s*,\s*\d+)*\]/g, ' ')
    .split(/\s+/)
    .filter((w) => /[A-Za-z0-9]/.test(w)).length;
}

export default function ArticlePage() {
  const { run, reloadRun } = useRunOutlet();
  const toast = useToast();
  const [article, setArticle] = useState<ArticleResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [notReady, setNotReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draftTitle, setDraftTitle] = useState('');
  const [draftMarkdown, setDraftMarkdown] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await api.getArticle(run.run_id);
      setArticle(data);
      setNotReady(false);
      setError(null);
    } catch (err) {
      const status = (err as { status?: number })?.status;
      if (status === 404) {
        setNotReady(true);
        setError(null);
      } else {
        setError(errorMessage(err));
      }
    } finally {
      setLoading(false);
    }
  }, [run.run_id]);

  useEffect(() => {
    if (!editing) void load();
  }, [load, run.updated_at, editing]);

  // If the run leaves the editable state while editing, exit edit mode.
  useEffect(() => {
    if (article && editing && !article.can_edit) setEditing(false);
  }, [article, editing]);

  const previewMarkdown = editing ? draftMarkdown : article?.markdown ?? '';
  const toc = useMemo(() => tableOfContents(previewMarkdown), [previewMarkdown]);
  const liveWordCount = useMemo(
    () => (editing ? approxWords(draftMarkdown) : article?.word_count ?? 0),
    [editing, draftMarkdown, article?.word_count],
  );

  function startEditing() {
    if (!article) return;
    setDraftTitle(article.title);
    setDraftMarkdown(article.markdown);
    setSaveError(null);
    setEditing(true);
  }

  async function handleSave() {
    if (!article) return;
    if (draftMarkdown.trim().length < 100) {
      setSaveError('The article Markdown is too short (minimum 100 characters).');
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      const updated = await api.updateArticle(run.run_id, {
        markdown: draftMarkdown,
        title: draftTitle.trim() || null,
      });
      setArticle(updated);
      setEditing(false);
      toast.success('Article saved. It remains awaiting your approval.');
      await reloadRun(true);
    } catch (err) {
      setSaveError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleCopy() {
    if (!article) return;
    try {
      await navigator.clipboard.writeText(article.markdown);
      setCopied(true);
      toast.success('Markdown copied to clipboard.');
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error('Could not access the clipboard. Use Download .md instead.');
    }
  }

  if (loading && !article && !notReady) {
    return (
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_330px]">
        <div className="card space-y-4 p-6">
          <div className="skeleton h-8 w-3/4" />
          <div className="skeleton h-4 w-1/2" />
          <div className="skeleton h-4 w-full" />
          <div className="skeleton h-4 w-full" />
          <div className="skeleton h-40 w-full" />
        </div>
        <div className="space-y-4">
          <div className="card h-40 p-5"><div className="skeleton h-full w-full" /></div>
          <div className="card h-56 p-5"><div className="skeleton h-full w-full" /></div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="card mx-auto max-w-xl p-8 text-center">
        <AlertTriangle className="mx-auto h-6 w-6 text-rose-300" />
        <h2 className="mt-3 text-lg font-bold text-white">Could not load the article</h2>
        <p className="mt-1.5 text-sm text-slate-400">{error}</p>
        <button type="button" className="btn-secondary mt-4" onClick={() => void load()}>
          <RefreshCw className="h-4 w-4" /> Try again
        </button>
      </div>
    );
  }

  if (notReady || !article) {
    const inProgress = run.status === 'queued' || run.status === 'running';
    return (
      <div className="card mx-auto max-w-2xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/10 ring-1 ring-inset ring-indigo-400/25">
          {inProgress ? <Loader2 className="h-5 w-5 animate-spin text-indigo-300" /> : <FileText className="h-5 w-5 text-indigo-300" />}
        </div>
        <h2 className="mt-4 text-lg font-bold text-white">
          {inProgress ? 'The article is still being written' : run.status === 'failed' ? 'No article was produced' : 'Article not generated yet'}
        </h2>
        <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-400">
          {inProgress
            ? 'The Writer, Fact-checker, Editor and SEO Agent are still working. This page will update automatically when the final draft is ready.'
            : run.status === 'failed'
              ? run.error_message ?? 'The pipeline stopped before reaching the Editor stage.'
              : 'Wait for the Editor stage to finish, then reload this page.'}
        </p>
        <Link to={`/runs/${run.run_id}`} className="btn-secondary mt-5">
          View pipeline <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    );
  }

  const fc = article.fact_check_summary;
  const pending = article.run_status === 'awaiting_approval';
  const approved = article.run_status === 'approved';

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-indigo-300">Article editor</p>
            <RunStatusBadge status={article.run_status} />
            {article.fact_check_summary?.approved ? (
              <FactCheckStatusBadge status={fc?.overall_status} approved={fc?.approved} />
            ) : null}
            {article.is_human_edited ? (
              <span className="rounded-full bg-sky-500/10 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-sky-300 ring-1 ring-inset ring-sky-400/25">
                Human-edited
              </span>
            ) : null}
          </div>
          {editing ? (
            <div className="mt-3">
              <label htmlFor="article-title" className="label">Article title</label>
              <input
                id="article-title"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                maxLength={220}
                className="input max-w-3xl text-lg font-semibold"
              />
            </div>
          ) : (
            <h1 className="mt-2 max-w-4xl text-balance text-2xl font-extrabold leading-tight tracking-tight text-white sm:text-3xl">
              {article.title}
            </h1>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-500">
            <span>{formatNumber(liveWordCount)} words{editing ? ' (approx.)' : ` / target ${formatNumber(article.target_word_count)}`}</span>
            <span>Draft v{article.draft_version}</span>
            <span>{article.source_count} sources</span>
            <span>{article.citations_used.length} cited refs</span>
            {article.updated_at ? <span>Updated {formatDateTime(article.updated_at)}</span> : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!editing && article.can_edit ? (
            <button type="button" className="btn-secondary" onClick={startEditing}>
              <PencilLine className="h-4 w-4" /> Edit Markdown
            </button>
          ) : null}
          {!editing && approved ? (
            <span className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-400/20 bg-emerald-500/[0.07] px-3 py-2.5 text-xs font-medium text-emerald-200">
              <Lock className="h-3.5 w-3.5" /> Approved · locked
            </span>
          ) : null}
          {!editing ? (
            <>
              <button type="button" className="btn-secondary" onClick={() => void handleCopy()}>
                {copied ? <ClipboardCheck className="h-4 w-4 text-emerald-300" /> : <Copy className="h-4 w-4" />}
                Copy
              </button>
              <a href={api.exportUrl(run.run_id)} download className="btn-secondary">
                <Download className="h-4 w-4" /> Download .md
              </a>
            </>
          ) : null}
          {pending && !editing ? (
            <Link to={`/runs/${run.run_id}/approval`} className="btn-primary">
              Review &amp; Approve <ArrowRight className="h-4 w-4" />
            </Link>
          ) : null}
        </div>
      </div>

      {/* State banners */}
      {approved ? (
        <div className="flex items-start gap-3 rounded-2xl border border-emerald-400/25 bg-emerald-500/[0.07] p-4 text-sm">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
          <div>
            <p className="font-semibold text-emerald-100">Approved by a human reviewer</p>
            <p className="mt-0.5 text-[13px] leading-relaxed text-emerald-200/75">
              This article is finalized and locked. Download the Markdown or copy it into your publishing workflow.
            </p>
          </div>
        </div>
      ) : null}

      {pending && article.is_human_edited ? (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-400/25 bg-amber-500/[0.07] p-4 text-sm">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
          <div>
            <p className="font-semibold text-amber-100">Your manual edits are not covered by the automated fact-check</p>
            <p className="mt-0.5 text-[13px] leading-relaxed text-amber-200/75">
              The Fact-checker verified draft v{fc?.draft_version ?? article.draft_version} before you edited the Markdown.
              Re-read changed claims and citations carefully before approving.
            </p>
          </div>
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_330px]">
        {/* Article panel */}
        <div className="min-w-0 space-y-4">
          <div className="card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.06] bg-ink-900/40 px-4 py-3 sm:px-5">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-300">
                {editing ? (
                  <>
                    <PencilLine className="h-3.5 w-3.5 text-amber-300" /> Editing Markdown — live preview
                  </>
                ) : (
                  <>
                    <Eye className="h-3.5 w-3.5 text-indigo-300" /> Rendered article
                  </>
                )}
              </div>
              <div className="flex items-center gap-3 text-[11px] text-slate-500">
                <span>Inline citations like <span className="rounded bg-violet-500/15 px-1 font-semibold text-violet-300">[1]</span> link to references</span>
              </div>
            </div>

            {editing ? (
              <div className="space-y-4 p-4 sm:p-5">
                <div className="rounded-xl border border-amber-400/20 bg-amber-500/[0.05] px-3.5 py-2.5 text-xs leading-relaxed text-amber-200/85">
                  Edit the full Markdown below, including headings, citations and the References list. Saving updates the
                  stored article and marks it as human-edited. This run is locked once approved.
                </div>
                <div className="grid gap-4 2xl:grid-cols-2">
                  <div>
                    <label htmlFor="markdown-editor" className="label">Markdown source</label>
                    <textarea
                      id="markdown-editor"
                      value={draftMarkdown}
                      onChange={(e) => setDraftMarkdown(e.target.value)}
                      spellCheck={false}
                      className="input min-h-[560px] resize-y whitespace-pre-wrap font-mono text-[12.5px] leading-relaxed"
                    />
                  </div>
                  <div className="min-w-0">
                    <p className="label">Live preview</p>
                    <div className="max-h-[720px] overflow-y-auto rounded-xl border border-white/[0.08] bg-ink-900/40 p-4 sm:p-5">
                      <MarkdownArticle markdown={draftMarkdown} />
                    </div>
                  </div>
                </div>
                {saveError ? (
                  <div className="flex items-start gap-2 rounded-xl border border-rose-400/25 bg-rose-500/[0.08] p-3 text-sm text-rose-200">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
                    {saveError}
                  </div>
                ) : null}
                <div className="flex flex-col-reverse gap-2 border-t border-white/[0.06] pt-4 sm:flex-row sm:justify-end">
                  <button type="button" className="btn-secondary" onClick={() => setEditing(false)} disabled={saving}>
                    <X className="h-4 w-4" /> Cancel
                  </button>
                  <button type="button" className="btn-primary" onClick={() => void handleSave()} disabled={saving}>
                    {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                    {saving ? 'Saving…' : 'Save changes'}
                  </button>
                </div>
              </div>
            ) : (
              <div className="p-5 sm:p-7 lg:p-9">
                <MarkdownArticle markdown={article.markdown} />
              </div>
            )}
          </div>
        </div>

        {/* Sidebar */}
        <aside className="space-y-4">
          {toc.length > 0 ? (
            <section className="card p-4">
              <div className="flex items-center gap-2">
                <List className="h-4 w-4 text-indigo-300" />
                <h2 className="text-sm font-bold text-white">Table of contents</h2>
              </div>
              <nav className="mt-3 space-y-1">
                {toc.map((heading) => (
                  <a
                    key={heading.id}
                    href={`#${heading.id}`}
                    className={`block rounded-lg py-1.5 pr-2 text-[12.5px] leading-snug transition hover:bg-white/[0.05] hover:text-white ${
                      heading.level === 3 ? 'pl-6 text-slate-500' : 'pl-2.5 font-medium text-slate-300'
                    }`}
                  >
                    {heading.text}
                  </a>
                ))}
              </nav>
            </section>
          ) : null}

          <section className="card p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-300" />
                <h2 className="text-sm font-bold text-white">Fact-check summary</h2>
              </div>
              <Link to={`/runs/${run.run_id}/fact-check`} className="text-[11px] font-medium text-indigo-300 hover:text-indigo-200">
                Full report
              </Link>
            </div>
            {fc ? (
              <>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <FactCheckStatusBadge status={fc.overall_status} approved={fc.approved} />
                  <span className="text-[11px] text-slate-500">draft v{fc.draft_version}</span>
                </div>
                <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-lg bg-emerald-500/[0.07] px-2.5 py-2 ring-1 ring-inset ring-emerald-400/15">
                    <p className="font-mono text-base font-bold text-emerald-300">{fc.verified}</p>
                    <p className="text-[10.5px] text-slate-400">Verified</p>
                  </div>
                  <div className="rounded-lg bg-sky-500/[0.07] px-2.5 py-2 ring-1 ring-inset ring-sky-400/15">
                    <p className="font-mono text-base font-bold text-sky-300">{fc.partially_supported}</p>
                    <p className="text-[10.5px] text-slate-400">Partial</p>
                  </div>
                  <div className="rounded-lg bg-amber-500/[0.07] px-2.5 py-2 ring-1 ring-inset ring-amber-400/15">
                    <p className="font-mono text-base font-bold text-amber-300">{fc.unsupported}</p>
                    <p className="text-[10.5px] text-slate-400">Unsupported</p>
                  </div>
                  <div className="rounded-lg bg-rose-500/[0.07] px-2.5 py-2 ring-1 ring-inset ring-rose-400/15">
                    <p className="font-mono text-base font-bold text-rose-300">{fc.contradicted}</p>
                    <p className="text-[10.5px] text-slate-400">Contradicted</p>
                  </div>
                </div>
                <p className="mt-2.5 text-[11.5px] text-slate-500">
                  {fc.total_claims} claims checked · {fc.citation_issues} citation issue{fc.citation_issues === 1 ? '' : 's'}
                </p>
                {!fc.checked_draft_matches_article ? (
                  <p className="mt-2.5 rounded-lg border border-amber-400/20 bg-amber-500/[0.06] px-2.5 py-2 text-[11.5px] leading-relaxed text-amber-200/85">
                    {article.is_human_edited
                      ? 'The article was edited manually after this fact-check ran.'
                      : 'This report refers to a different draft version than the published article.'}
                  </p>
                ) : null}
              </>
            ) : (
              <p className="mt-3 text-xs text-slate-500">No fact-check report is available for this article.</p>
            )}
          </section>

          <section className="card p-4">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-violet-300" />
              <h2 className="text-sm font-bold text-white">SEO metadata</h2>
            </div>
            {article.seo ? (
              <div className="mt-3 space-y-3.5 text-xs">
                <div>
                  <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">SEO title</p>
                  <p className="mt-1 font-medium leading-snug text-slate-200">{article.seo.seo_title}</p>
                </div>
                <div>
                  <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                    Meta description <span className="font-normal normal-case tracking-normal text-slate-600">({article.seo.meta_description.length} chars)</span>
                  </p>
                  <p className="mt-1 leading-relaxed text-slate-400">{article.seo.meta_description}</p>
                </div>
                <div>
                  <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">URL slug</p>
                  <p className="mt-1 break-all rounded-lg bg-white/[0.04] px-2.5 py-1.5 font-mono text-[11px] text-indigo-200">
                    /{article.seo.slug}
                  </p>
                </div>
                <div>
                  <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Primary keyword</p>
                  <p className="mt-1 font-medium text-slate-200">{article.seo.primary_keyword}</p>
                </div>
                {article.seo.secondary_keywords.length > 0 ? (
                  <div>
                    <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Secondary keywords</p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {article.seo.secondary_keywords.map((kw) => (
                        <span key={kw} className="rounded-md border border-white/[0.07] bg-white/[0.03] px-2 py-0.5 text-[11px] text-slate-400">
                          {kw}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}
                {article.seo.tags.length > 0 ? (
                  <div>
                    <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Tags</p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {article.seo.tags.map((tag) => (
                        <span key={tag} className="rounded-full bg-violet-500/10 px-2.5 py-0.5 text-[11px] font-medium text-violet-200 ring-1 ring-inset ring-violet-400/20">
                          #{tag}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}
                <div>
                  <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Suggested excerpt</p>
                  <p className="mt-1 leading-relaxed text-slate-400">{article.seo.excerpt}</p>
                </div>
              </div>
            ) : (
              <p className="mt-3 text-xs text-slate-500">SEO metadata will appear after the SEO Agent completes.</p>
            )}
          </section>

          <section className="card p-4">
            <div className="flex items-center gap-2">
              <Search className="h-4 w-4 text-sky-300" />
              <h2 className="text-sm font-bold text-white">References</h2>
            </div>
            <ul className="mt-3 space-y-2">
              {article.references.map((ref) => (
                <li key={ref.ref} className="flex items-start gap-2">
                  <span className="mt-0.5 inline-flex h-5 min-w-5 shrink-0 items-center justify-center rounded bg-violet-500/10 px-1 font-mono text-[10px] font-semibold text-violet-300">
                    {ref.ref}
                  </span>
                  <a
                    href={ref.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="group min-w-0 flex-1 text-[12px] leading-snug text-slate-300 transition hover:text-indigo-200"
                  >
                    <span className="inline-flex items-start gap-1">
                      {truncate(ref.title, 72)}
                      <ExternalLink className="mt-0.5 h-3 w-3 shrink-0 text-slate-500 group-hover:text-indigo-300" />
                    </span>
                    <span className="mt-0.5 block text-[10.5px] text-slate-500">{ref.domain}</span>
                  </a>
                </li>
              ))}
            </ul>
            <Link to={`/runs/${run.run_id}/sources`} className="mt-3 inline-flex items-center gap-1 text-[11.5px] font-medium text-indigo-300 hover:text-indigo-200">
              Inspect all sources &amp; findings <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </section>
        </aside>
      </div>
    </div>
  );
}
