import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FilePlus2,
  Globe,
  KeyRound,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Wand2,
} from 'lucide-react';
import { api, ApiError, errorMessage } from '../services/api';
import type { HealthResponse } from '../types';
import { AgentIcon } from '../components/AgentIcon';

const SUGGESTED_TOPICS = [
  'Is FastAPI better than Django for building modern APIs?',
  'Python vs Go: Which is better for backend development?',
  'Will AI replace junior software developers?',
  'Are microservices worth using in small projects?',
  'Is Rust actually safer than C++?',
  'Is PostgreSQL better than MongoDB for modern applications?',
];

const LENGTH_OPTIONS = [800, 1200, 1500, 2000, 2500];

const STYLE_OPTIONS = [
  'Professional and analytical',
  'Conversational and accessible',
  'Academic and rigorous',
  'Practical and example-driven',
  'Concise and executive',
];

const AUDIENCE_OPTIONS = [
  'Software developers',
  'IT students',
  'Engineering managers',
  'Technical bloggers',
  'Technology enthusiasts',
  'Data scientists',
];

const PIPELINE_PREVIEW = [
  { name: 'researcher', label: 'Researcher', text: 'Plans questions, searches keyless public sources, fetches pages and extracts only verified findings.' },
  { name: 'critical_analysis', label: 'Critical Analyst', text: 'Compares positions, conflicts and evidence quality. Builds conditional conclusions, not a lazy winner.' },
  { name: 'outliner', label: 'Outliner', text: 'Turns the corpus and analysis into a thesis-driven outline with source-linked claims.' },
  { name: 'writer', label: 'Writer', text: 'Writes the full Markdown article with numbered inline citations to real sources.' },
  { name: 'fact_checker', label: 'Fact-checker', text: 'Extracts factual claims, verifies them against the corpus and rejects unsupported work.' },
  { name: 'editor', label: 'Editor', text: 'Polishes clarity and flow while preserving every citation and caveat.' },
  { name: 'seo_agent', label: 'SEO Agent', text: 'Creates accurate titles, meta descriptions, slugs and tags — no clickbait.' },
];

export default function NewResearchPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [topic, setTopic] = useState(searchParams.get('topic') ?? '');
  const [audience, setAudience] = useState('Software developers');
  const [wordCount, setWordCount] = useState(1500);
  const [style, setStyle] = useState(STYLE_OPTIONS[0]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthFailed, setHealthFailed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [existingRunId, setExistingRunId] = useState<string | null>(null);

  const loadHealth = () => {
    setHealthLoading(true);
    api
      .health()
      .then((data) => {
        setHealth(data);
        setHealthFailed(false);
      })
      .catch(() => setHealthFailed(true))
      .finally(() => setHealthLoading(false));
  };

  useEffect(() => {
    loadHealth();
  }, []);

  const trimmedTopic = topic.trim();
  const topicTooShort = trimmedTopic.length > 0 && trimmedTopic.length < 10;
  const canSubmit =
    !submitting && trimmedTopic.length >= 10 && trimmedTopic.length <= 500 && !healthLoading && !!health?.llm_configured;

  const readMinutes = useMemo(() => Math.max(1, Math.round(wordCount / 200)), [wordCount]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    setExistingRunId(null);
    try {
      const created = await api.createResearch({
        topic: trimmedTopic,
        target_audience: audience.trim() || 'Software developers',
        target_word_count: wordCount,
        writing_style: style,
      });
      navigate(`/runs/${created.run_id}`);
    } catch (err) {
      if (err instanceof ApiError && err.existingRunId) {
        setExistingRunId(err.existingRunId);
      }
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-indigo-300">New research</p>
          <h1 className="mt-1.5 text-2xl font-extrabold tracking-tight text-white sm:text-3xl">
            What should we investigate?
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
            Ask a real technology question. DevDigest will gather evidence from the public web, weigh competing
            arguments, write a cited article, fact-check it and bring it back to you for approval.
          </p>
        </div>
        <Link to="/" className="btn-ghost self-start sm:self-auto">
          Back to dashboard
        </Link>
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_390px]">
        <form onSubmit={handleSubmit} className="card overflow-hidden">
          <div className="border-b border-white/[0.06] bg-gradient-to-r from-indigo-500/[0.08] via-transparent to-violet-500/[0.06] px-5 py-4 sm:px-6">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Wand2 className="h-4 w-4 text-indigo-300" /> Research brief
            </div>
            <p className="mt-1 text-xs text-slate-400">
              These four inputs guide every agent. Defaults work well for most technical comparisons.
            </p>
          </div>

          <div className="space-y-6 p-5 sm:p-6">
            {(healthFailed || (health && !health.llm_configured && !healthLoading)) && (
              <div className="flex items-start gap-3 rounded-xl border border-amber-400/25 bg-amber-500/[0.07] p-3.5 text-sm">
                {healthFailed ? (
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
                ) : (
                  <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-amber-100">
                    {healthFailed ? 'Backend is not reachable' : 'DeepSeek API key required for live research'}
                  </p>
                  {healthFailed ? (
                    <p className="mt-0.5 text-amber-200/80">
                      Start the FastAPI backend, then{' '}
                      <button type="button" className="underline hover:text-white" onClick={loadHealth}>
                        retry the connection
                      </button>
                      .
                    </p>
                  ) : (
                    <>
                      <p className="mt-0.5 text-amber-200/80">
                        No additional API keys are needed. Copy <code className="kbd">.env.example</code> to{' '}
                        <code className="kbd">.env</code>, set <code className="kbd">DEEPSEEK_API_KEY</code>, and restart
                        the backend.
                      </p>
                      <p className="mt-1.5 text-xs text-amber-200/70">
                        Without a key, you can still explore the labelled demonstration run on the dashboard.
                      </p>
                    </>
                  )}
                </div>
              </div>
            )}

            <div>
              <div className="flex items-center justify-between">
                <label htmlFor="topic" className="label mb-0">
                  Topic or research question <span className="text-rose-300">*</span>
                </label>
                <span className={`text-[11px] ${trimmedTopic.length > 500 ? 'text-rose-300' : 'text-slate-500'}`}>
                  {trimmedTopic.length}/500
                </span>
              </div>
              <textarea
                id="topic"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                rows={3}
                maxLength={500}
                placeholder="e.g. Is FastAPI better than Django for building modern APIs?"
                className="input mt-1.5 resize-y text-[15px] leading-relaxed"
                aria-invalid={topicTooShort || trimmedTopic.length > 500}
                required
              />
              {topicTooShort ? (
                <p className="mt-1.5 text-xs text-rose-300">Add a little more detail — at least 10 characters.</p>
              ) : (
                <p className="mt-1.5 text-xs text-slate-500">
                  A specific, debatable question produces a sharper analysis than a broad keyword.
                </p>
              )}
              <div className="mt-3 flex flex-wrap gap-2">
                {SUGGESTED_TOPICS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => setTopic(suggestion)}
                    className={`rounded-lg border px-2.5 py-1.5 text-left text-xs transition ${
                      trimmedTopic === suggestion
                        ? 'border-indigo-400/40 bg-indigo-500/15 text-indigo-100'
                        : 'border-white/[0.08] bg-white/[0.03] text-slate-400 hover:border-white/20 hover:text-slate-200'
                    }`}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-5 sm:grid-cols-2">
              <div>
                <label htmlFor="audience" className="label">
                  Target audience
                </label>
                <input
                  id="audience"
                  list="audience-options"
                  value={audience}
                  onChange={(e) => setAudience(e.target.value)}
                  maxLength={250}
                  className="input"
                  placeholder="Software developers"
                />
                <datalist id="audience-options">
                  {AUDIENCE_OPTIONS.map((option) => (
                    <option key={option} value={option} />
                  ))}
                </datalist>
                <p className="mt-1.5 text-xs text-slate-500">Shapes vocabulary, depth and examples.</p>
              </div>

              <div>
                <label htmlFor="style" className="label">
                  Writing style
                </label>
                <select id="style" value={style} onChange={(e) => setStyle(e.target.value)} className="input appearance-none">
                  {STYLE_OPTIONS.map((option) => (
                    <option key={option} value={option} className="bg-ink-850">
                      {option}
                    </option>
                  ))}
                </select>
                <p className="mt-1.5 text-xs text-slate-500">Tone the Editor and Writer should maintain.</p>
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between">
                <span className="label mb-0">Desired article length</span>
                <span className="text-xs text-slate-400">
                  {wordCount.toLocaleString()} words · ~{readMinutes} min read
                </span>
              </div>
              <div className="mt-2 grid grid-cols-3 gap-2 sm:grid-cols-5">
                {LENGTH_OPTIONS.map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => setWordCount(option)}
                    className={`rounded-xl border px-3 py-2.5 text-sm font-semibold transition ${
                      wordCount === option
                        ? 'border-indigo-400/50 bg-gradient-to-br from-indigo-500/20 to-violet-500/10 text-white shadow-glow'
                        : 'border-white/[0.08] bg-white/[0.03] text-slate-400 hover:border-white/20 hover:text-slate-200'
                    }`}
                    aria-pressed={wordCount === option}
                  >
                    {option.toLocaleString()}
                  </button>
                ))}
              </div>
              <p className="mt-2 text-xs text-slate-500">
                The Writer aims for the target and the Editor checks length (± tolerances) without padding.
              </p>
            </div>

            {error ? (
              <div className="rounded-xl border border-rose-400/25 bg-rose-500/[0.08] p-3.5 text-sm text-rose-200">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-300" />
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold text-rose-100">Could not start the research run</p>
                    <p className="mt-0.5 break-words text-rose-200/85">{error}</p>
                    {existingRunId ? (
                      <Link to={`/runs/${existingRunId}`} className="btn-secondary mt-3 border-rose-300/20 bg-rose-500/10 text-rose-100">
                        Open the existing run <ArrowRight className="h-4 w-4" />
                      </Link>
                    ) : null}
                  </div>
                </div>
              </div>
            ) : null}

            <div className="flex flex-col-reverse gap-3 border-t border-white/[0.06] pt-5 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-xs leading-relaxed text-slate-500">
                Estimated runtime: a few minutes depending on source retrieval and whether the Fact-checker requests a revision.
              </p>
              <button type="submit" className="btn-primary shrink-0 px-5 py-3 text-[15px]" disabled={!canSubmit}>
                {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                {submitting ? 'Starting research…' : 'Start Research'}
              </button>
            </div>

            {!healthLoading && health && !health.llm_configured ? (
              <p className="-mt-2 text-right text-[11px] text-amber-300/80">
                Start is disabled until DEEPSEEK_API_KEY is configured on the backend.
              </p>
            ) : null}
          </div>
        </form>

        <aside className="space-y-6">
          <section className="card p-5">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-indigo-300" />
              <h2 className="text-sm font-bold text-white">What happens after you start</h2>
            </div>
            <ol className="mt-4 space-y-3.5">
              {PIPELINE_PREVIEW.map((agent, idx) => (
                <li key={agent.name} className="flex gap-3">
                  <div className="flex flex-col items-center">
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-indigo-300">
                      <AgentIcon name={agent.name} className="h-3.5 w-3.5" />
                    </span>
                    {idx < PIPELINE_PREVIEW.length - 1 ? <span className="mt-1 h-full w-px flex-1 bg-white/[0.07]" /> : null}
                  </div>
                  <div className="pb-0.5">
                    <p className="text-[13px] font-semibold text-slate-100">{agent.label}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{agent.text}</p>
                  </div>
                </li>
              ))}
            </ol>
            <div className="mt-4 flex items-start gap-3 rounded-xl border border-violet-400/20 bg-violet-500/[0.07] p-3.5">
              <UserCheck className="mt-0.5 h-4 w-4 shrink-0 text-violet-300" />
              <div>
                <p className="text-xs font-semibold text-violet-100">Human approval gate</p>
                <p className="mt-0.5 text-[11.5px] leading-relaxed text-violet-200/70">
                  After SEO metadata is generated the LangGraph run pauses. You review the article, sources and
                  fact-check report, then approve or send specific feedback back to the Writer.
                </p>
              </div>
            </div>
          </section>

          <section className="card p-5">
            <h2 className="text-sm font-bold text-white">Configuration</h2>
            <div className="mt-3 space-y-2.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <Sparkles className="h-3.5 w-3.5" /> LLM provider
                </span>
                <span className="text-right font-medium text-slate-200">
                  {healthLoading ? '…' : health ? `DeepSeek · ${health.llm_model}` : 'Unavailable'}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <KeyRound className="h-3.5 w-3.5" /> Required key
                </span>
                <span
                  className={`inline-flex items-center gap-1.5 font-medium ${
                    healthLoading ? 'text-slate-400' : health?.llm_configured ? 'text-emerald-300' : 'text-amber-300'
                  }`}
                >
                  {healthLoading ? (
                    '…'
                  ) : health?.llm_configured ? (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5" /> DEEPSEEK_API_KEY set
                    </>
                  ) : (
                    'Missing DEEPSEEK_API_KEY'
                  )}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <Globe className="h-3.5 w-3.5" /> Web research
                </span>
                <span className="font-medium text-slate-200">Keyless public sources</span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <ShieldCheck className="h-3.5 w-3.5" /> Tracing
                </span>
                <span className="font-medium text-slate-200">
                  {healthLoading ? '…' : health ? (health.langsmith_enabled ? 'LangSmith + local JSONL' : 'Local JSONL') : '—'}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <Clock className="h-3.5 w-3.5" /> Max fact-check revisions
                </span>
                <span className="font-medium text-slate-200">{health?.max_revisions ?? 3}</span>
              </div>
            </div>
            <p className="mt-3 border-t border-white/[0.06] pt-3 text-[11px] leading-relaxed text-slate-500">
              Only a DeepSeek key is mandatory. Search, page retrieval, SQLite persistence and local JSONL tracing work
              without any extra accounts.
            </p>
          </section>
        </aside>
      </div>
    </div>
  );
}
