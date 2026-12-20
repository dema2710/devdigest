import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  ExternalLink,
  Globe,
  Link2,
  Loader2,
  Quote,
  RefreshCw,
  Scale,
  Search,
  ShieldAlert,
  Swords,
} from 'lucide-react';
import { api, errorMessage } from '../services/api';
import { useRunOutlet } from '../hooks/useRunOutlet';
import type { SourceFinding, SourceOut, SourcesResponse } from '../types';
import {
  SOURCE_TYPE_LABELS,
  SOURCE_TYPE_STYLES,
  credibilityBadge,
  credibilityLabel,
  FINDING_TYPE_STYLES,
  formatDateTime,
  formatShortDate,
  truncate,
} from '../lib/format';

function FindingCard({ finding }: { finding: SourceFinding }) {
  const typeStyle = FINDING_TYPE_STYLES[finding.finding_type] ?? FINDING_TYPE_STYLES.fact;
  return (
    <div className="rounded-xl border border-white/[0.06] bg-ink-900/50 p-3.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-md px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide ring-1 ring-inset ${typeStyle}`}>
          {finding.finding_type}
        </span>
        <span className="text-[10.5px] text-slate-500">confidence: {finding.confidence}</span>
        {finding.topics?.length ? (
          <span className="ml-auto text-[10.5px] text-slate-600">{finding.topics.slice(0, 3).map((t) => `#${t}`).join(' ')}</span>
        ) : null}
      </div>
      <p className="mt-2 text-[13.5px] leading-relaxed text-slate-200">{finding.statement}</p>
      {finding.evidence_quote ? (
        <blockquote className="mt-2.5 flex gap-2 rounded-lg border-l-2 border-violet-400/50 bg-violet-500/[0.05] px-3 py-2 text-[12.5px] italic leading-relaxed text-slate-300">
          <Quote className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-300/70" />
          <span>“{finding.evidence_quote}”</span>
        </blockquote>
      ) : (
        <p className="mt-2 text-[11px] italic text-slate-600">No verbatim quote verified for this finding.</p>
      )}
    </div>
  );
}

function SourceCard({ source }: { source: SourceOut }) {
  const typeLabel = SOURCE_TYPE_LABELS[source.source_type] ?? source.source_type;
  const typeStyle = SOURCE_TYPE_STYLES[source.source_type] ?? SOURCE_TYPE_STYLES.other;
  return (
    <article className="card overflow-hidden">
      <div className="border-b border-white/[0.06] bg-gradient-to-r from-white/[0.025] to-transparent p-4 sm:p-5">
        <div className="flex items-start gap-3.5">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500/25 to-violet-500/15 font-mono text-sm font-bold text-indigo-200 ring-1 ring-inset ring-indigo-400/25">
            {source.ref}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
              <h3 className="min-w-0 text-[15px] font-semibold leading-snug text-white sm:text-base">
                <a
                  href={source.url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="inline-flex items-start gap-1.5 transition hover:text-indigo-200"
                >
                  <span className="break-words">{source.title}</span>
                  <ExternalLink className="mt-1 h-3.5 w-3.5 shrink-0 text-slate-500" />
                </a>
              </h3>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className={`rounded-full px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-wide ring-1 ring-inset ${typeStyle}`}>
                  {typeLabel}
                </span>
                <span
                  className={`rounded-full px-2.5 py-1 text-[10.5px] font-semibold ring-1 ring-inset ${credibilityBadge(source.credibility_level)}`}
                  title={`Credibility score ${source.credibility_score}/100 based on domain type, documentation status and provenance`}
                >
                  {credibilityLabel(source.credibility_level)} · {source.credibility_score}/100
                </span>
              </div>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11.5px] text-slate-500">
              <span className="inline-flex items-center gap-1.5">
                <Globe className="h-3.5 w-3.5" /> {source.domain}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CalendarDays className="h-3.5 w-3.5" />
                {source.publication_date ? `Published ${formatShortDate(source.publication_date)}` : 'Publication date not available'}
              </span>
              <span>Relevance {Math.round(source.relevance_score * 100)}%</span>
              {source.retrieved_at ? <span>Fetched {formatDateTime(source.retrieved_at)}</span> : null}
            </div>
          </div>
        </div>

        {source.description ? (
          <p className="mt-3.5 pl-0 text-[13.5px] leading-relaxed text-slate-300 sm:pl-[52px]">{source.description}</p>
        ) : null}
        <div className="mt-2.5 sm:pl-[52px]">
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex max-w-full items-center gap-1.5 break-all text-xs text-indigo-300/90 transition hover:text-indigo-200"
          >
            <Link2 className="h-3.5 w-3.5 shrink-0" />
            <span className="break-all">{source.url}</span>
          </a>
        </div>
      </div>

      <div className="p-4 sm:p-5">
        <div className="mb-3 flex items-center justify-between">
          <h4 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">
            Extracted findings ({source.findings.length})
          </h4>
          <span className="text-[11px] text-slate-600">Grounded in the retrieved page</span>
        </div>
        {source.findings.length === 0 ? (
          <p className="rounded-xl border border-dashed border-white/10 p-4 text-center text-xs text-slate-500">
            No findings were extracted from this source.
          </p>
        ) : (
          <div className="space-y-2.5">
            {source.findings.map((finding, idx) => (
              <FindingCard key={finding.id || `${source.ref}-${idx}`} finding={finding} />
            ))}
          </div>
        )}
      </div>
    </article>
  );
}

export default function SourcesPage() {
  const { run } = useRunOutlet();
  const [data, setData] = useState<SourcesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const result = await api.getSources(run.run_id);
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

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <div className="skeleton h-8 w-64" />
        <div className="card space-y-3 p-5">
          <div className="skeleton h-4 w-40" />
          <div className="skeleton h-14 w-full" />
          <div className="skeleton h-14 w-full" />
        </div>
        {[0, 1].map((i) => (
          <div key={i} className="card space-y-3 p-5">
            <div className="skeleton h-5 w-2/3" />
            <div className="skeleton h-4 w-full" />
            <div className="skeleton h-16 w-full" />
          </div>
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

  const sources = data?.sources ?? [];
  if (!data || data.total === 0) {
    const inProgress = run.status === 'queued' || run.status === 'running';
    return (
      <div className="card mx-auto max-w-2xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/10 ring-1 ring-inset ring-indigo-400/25">
          {inProgress ? <Loader2 className="h-5 w-5 animate-spin text-indigo-300" /> : <Search className="h-5 w-5 text-indigo-300" />}
        </div>
        <h2 className="mt-4 text-lg font-bold text-white">
          {inProgress ? 'The Researcher is gathering sources' : run.status === 'failed' ? 'No sources were collected' : 'No research sources yet'}
        </h2>
        <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-400">
          {inProgress
            ? 'Real web pages will appear here as soon as the search, retrieval and extraction stages finish.'
            : run.status === 'failed'
              ? run.error_message ?? 'The run stopped before any usable source could be retrieved. DevDigest does not fabricate sources or citations.'
              : 'Sources are stored once the Researcher completes. Check the pipeline tab for the latest state.'}
        </p>
        <Link to={`/runs/${run.run_id}`} className="btn-secondary mt-5">
          View pipeline
        </Link>
      </div>
    );
  }

  const officialCount = sources.filter((s) => s.source_type === 'official_docs').length;
  const academicCount = sources.filter((s) => s.source_type === 'academic').length;
  const communityCount = sources.filter((s) => s.source_type === 'community').length;
  const totalFindings = sources.reduce((sum, s) => sum + s.findings.length, 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-indigo-300">Evidence base</p>
          <h2 className="mt-1.5 text-xl font-extrabold tracking-tight text-white sm:text-2xl">Research sources</h2>
          <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-slate-400">
            {sources.length} real pages retrieved from the public web, ranked by credibility and relevance.{' '}
            {totalFindings} findings were extracted, each tied to its source. Every URL below opens the original page.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {officialCount > 0 ? <span className="chip"><CheckCircle2 className="h-3.5 w-3.5 text-indigo-300" /> {officialCount} official docs</span> : null}
          {academicCount > 0 ? <span className="chip">{academicCount} academic</span> : null}
          {communityCount > 0 ? <span className="chip">{communityCount} community</span> : null}
          <span className="chip">{sources.length} total</span>
        </div>
      </div>

      {/* Research questions */}
      {data.research_questions.length > 0 ? (
        <section className="card p-5">
          <div className="flex items-center gap-2">
            <Search className="h-4 w-4 text-indigo-300" />
            <h3 className="text-sm font-bold text-white">Research questions the agents investigated</h3>
          </div>
          <div className="mt-3.5 grid gap-2.5 lg:grid-cols-2">
            {data.research_questions.map((q, idx) => (
              <div key={q.id || idx} className="flex gap-3 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3.5">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-indigo-500/10 font-mono text-[10.5px] font-semibold text-indigo-300">
                  {q.id || `Q${idx + 1}`}
                </span>
                <div>
                  <p className="text-[13.5px] font-medium leading-snug text-slate-200">{q.question}</p>
                  {q.rationale ? <p className="mt-1 text-xs leading-relaxed text-slate-500">{q.rationale}</p> : null}
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {/* Contradictions + limitations */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card p-5">
          <div className="flex items-center gap-2">
            <Swords className="h-4 w-4 text-amber-300" />
            <h3 className="text-sm font-bold text-white">Contradictory findings</h3>
          </div>
          {data.contradictory_findings.length === 0 ? (
            <p className="mt-3 rounded-xl border border-dashed border-white/10 p-3.5 text-xs leading-relaxed text-slate-500">
              No direct source contradictions were flagged during extraction. The Critical Analyst may still identify
              differences in emphasis or quality.
            </p>
          ) : (
            <ul className="mt-3.5 space-y-3">
              {data.contradictory_findings.map((c, idx) => (
                <li key={idx} className="rounded-xl border border-amber-400/15 bg-amber-500/[0.04] p-3.5">
                  <p className="text-[13px] leading-relaxed text-slate-200">{c.description}</p>
                  {c.positions.length > 0 ? (
                    <div className="mt-2.5 space-y-1.5">
                      {c.positions.map((pos, pIdx) => (
                        <div key={pIdx} className="flex gap-2 text-xs leading-relaxed text-slate-400">
                          <Scale className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300/70" />
                          <span>{pos}</span>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {c.source_refs.map((ref) => (
                      <span key={ref} className="rounded-md bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10.5px] text-slate-300">
                        [{ref}]
                      </span>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card p-5">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-rose-300" />
            <h3 className="text-sm font-bold text-white">Research limitations</h3>
          </div>
          {data.limitations.length === 0 ? (
            <p className="mt-3 rounded-xl border border-dashed border-white/10 p-3.5 text-xs leading-relaxed text-slate-500">
              No limitations were recorded by the Researcher.
            </p>
          ) : (
            <ul className="mt-3.5 space-y-2.5">
              {data.limitations.map((lim, idx) => (
                <li key={idx} className="flex gap-2.5 text-[13px] leading-relaxed text-slate-300">
                  <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-rose-400/70" />
                  <span>{lim}</span>
                </li>
              ))}
            </ul>
          )}
          {data.search_queries.length > 0 ? (
            <div className="mt-4 border-t border-white/[0.06] pt-3.5">
              <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">Search queries used</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {data.search_queries.map((q, idx) => (
                  <span key={idx} className="rounded-lg border border-white/[0.06] bg-white/[0.03] px-2 py-1 text-[11px] text-slate-400">
                    {q}
                  </span>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      </div>

      <div className="flex items-end justify-between gap-2 pt-1">
        <div>
          <h3 className="text-lg font-bold tracking-tight text-white">Retrieved pages</h3>
          <p className="mt-0.5 text-xs text-slate-500">Numbered [1]–[{sources.length}] exactly as cited in the article. Titles and URLs are clickable.</p>
        </div>
        {error ? <span className="text-xs text-amber-300">Refresh failed: {truncate(error, 80)}</span> : null}
      </div>

      <div className="space-y-4">
        {sources.map((source) => (
          <SourceCard key={source.ref} source={source} />
        ))}
      </div>
    </div>
  );
}
