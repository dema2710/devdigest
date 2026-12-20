import { Link } from 'react-router-dom';
import { ArrowLeft, Compass } from 'lucide-react';

export default function NotFoundPage() {
  return (
    <div className="card mx-auto max-w-xl p-10 text-center">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/10 ring-1 ring-inset ring-indigo-400/25">
        <Compass className="h-5 w-5 text-indigo-300" />
      </div>
      <p className="mt-4 font-mono text-xs text-slate-500">404</p>
      <h1 className="mt-1 text-2xl font-bold text-white">Page not found</h1>
      <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-slate-400">
        That route does not exist in DevDigest. Head back to your research workspace to open an existing run or start a
        new one.
      </p>
      <Link to="/" className="btn-primary mt-6">
        <ArrowLeft className="h-4 w-4" /> Back to dashboard
      </Link>
    </div>
  );
}
