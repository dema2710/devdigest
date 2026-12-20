import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  CircleDot,
  FilePlus2,
  FileText,
  LayoutDashboard,
  Radio,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { api } from '../services/api';
import type { HealthResponse } from '../types';

const WORKFLOW_STEPS = [
  'Researcher gathers real sources',
  'Critical Analyst compares arguments',
  'Outliner structures the thesis',
  'Writer drafts with citations',
  'Fact-checker verifies or rejects',
  'Editor polishes · you approve',
];

function Brand() {
  return (
    <Link to="/" className="group flex items-center gap-3">
      <span className="relative flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-electric-500 to-accent-500 shadow-glow">
        <FileText className="h-5 w-5 text-white" strokeWidth={2.2} />
        <span className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full border border-ink-900 bg-ink-850">
          <Sparkles className="h-2.5 w-2.5 text-violet-300" />
        </span>
      </span>
      <span className="leading-tight">
        <span className="block text-[17px] font-bold tracking-tight text-white">DevDigest</span>
        <span className="block text-[10.5px] font-medium uppercase tracking-[0.16em] text-slate-500">
          Multi-agent research
        </span>
      </span>
    </Link>
  );
}

function navClass({ isActive }: { isActive: boolean }) {
  return [
    'group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition',
    isActive
      ? 'bg-gradient-to-r from-indigo-500/20 to-violet-500/10 text-white ring-1 ring-inset ring-indigo-400/25'
      : 'text-slate-400 hover:bg-white/[0.05] hover:text-slate-100',
  ].join(' ');
}

export function AppShell() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthFailed, setHealthFailed] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .health()
      .then((data) => {
        if (active) setHealth(data);
      })
      .catch(() => {
        if (active) setHealthFailed(true);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="min-h-screen">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col border-r border-white/[0.06] bg-ink-900/75 backdrop-blur-xl lg:flex">
        <div className="px-5 pb-5 pt-6">
          <Brand />
        </div>

        <nav className="flex-1 space-y-6 overflow-y-auto px-3 pb-4">
          <div>
            <p className="mb-2 px-3 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-slate-500">
              Workspace
            </p>
            <div className="space-y-1">
              <NavLink to="/" end className={navClass}>
                <LayoutDashboard className="h-4 w-4" />
                Dashboard
              </NavLink>
              <NavLink to="/new" className={navClass}>
                <FilePlus2 className="h-4 w-4" />
                New Research
              </NavLink>
            </div>
          </div>

          <div>
            <p className="mb-3 px-3 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-slate-500">
              The pipeline
            </p>
            <ol className="relative space-y-2.5 px-3">
              {WORKFLOW_STEPS.map((step, index) => (
                <li key={step} className="flex items-start gap-2.5 text-[12px] leading-snug text-slate-400">
                  <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-white/10 bg-white/[0.04] font-mono text-[9px] text-slate-400">
                    {index + 1}
                  </span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
          </div>
        </nav>

        <div className="m-3 rounded-xl border border-white/[0.07] bg-ink-850/80 p-3.5">
          <div className="mb-2.5 flex items-center justify-between">
            <span className="text-[10.5px] font-semibold uppercase tracking-[0.16em] text-slate-500">
              Engine status
            </span>
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                healthFailed ? 'bg-rose-400' : health?.llm_configured ? 'bg-emerald-400' : 'bg-amber-400'
              }`}
            />
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 text-slate-400">
                <Activity className="h-3.5 w-3.5" /> LLM
              </span>
              <span className="font-medium text-slate-200">
                {healthFailed ? 'Backend offline' : health ? health.llm_model : '…'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 text-slate-400">
                <ShieldCheck className="h-3.5 w-3.5" /> Key
              </span>
              <span
                className={
                  healthFailed
                    ? 'font-medium text-rose-300'
                    : health?.llm_configured
                      ? 'font-medium text-emerald-300'
                      : 'font-medium text-amber-300'
                }
              >
                {healthFailed ? 'unreachable' : health?.llm_configured ? 'configured' : 'needs .env key'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 text-slate-400">
                {health?.langsmith_enabled ? <Radio className="h-3.5 w-3.5" /> : <CircleDot className="h-3.5 w-3.5" />}
                Tracing
              </span>
              <span className="font-medium text-slate-200">
                {health ? (health.langsmith_enabled ? 'LangSmith + local' : 'Local JSONL') : '…'}
              </span>
            </div>
          </div>
        </div>

        <p className="px-5 pb-5 text-[11px] leading-relaxed text-slate-500">
          Research technology. Understand the arguments. Publish with confidence.
        </p>
      </aside>

      {/* Mobile header */}
      <header className="sticky top-0 z-40 border-b border-white/[0.06] bg-ink-950/85 backdrop-blur-xl lg:hidden">
        <div className="flex items-center justify-between px-4 py-3">
          <Brand />
          <nav className="flex items-center gap-1">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `rounded-lg p-2 transition ${isActive ? 'bg-indigo-500/15 text-indigo-200' : 'text-slate-400 hover:bg-white/5 hover:text-white'}`
              }
              aria-label="Dashboard"
            >
              <LayoutDashboard className="h-5 w-5" />
            </NavLink>
            <NavLink
              to="/new"
              className={({ isActive }) =>
                `rounded-lg p-2 transition ${isActive ? 'bg-indigo-500/15 text-indigo-200' : 'text-slate-400 hover:bg-white/5 hover:text-white'}`
              }
              aria-label="New Research"
            >
              <FilePlus2 className="h-5 w-5" />
            </NavLink>
          </nav>
        </div>
      </header>

      <main className="lg:pl-64">
        <div className="mx-auto w-full max-w-[1360px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
