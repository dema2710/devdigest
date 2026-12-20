import { useEffect } from 'react';
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom';
import { AppShell } from './components/AppShell';
import { ToastProvider } from './components/Toast';
import DashboardPage from './pages/DashboardPage';
import NewResearchPage from './pages/NewResearchPage';
import RunLayout from './pages/RunLayout';
import PipelinePage from './pages/PipelinePage';
import SourcesPage from './pages/SourcesPage';
import ArticlePage from './pages/ArticlePage';
import FactCheckPage from './pages/FactCheckPage';
import ApprovalPage from './pages/ApprovalPage';
import NotFoundPage from './pages/NotFoundPage';

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <ScrollToTop />
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<DashboardPage />} />
            <Route path="new" element={<NewResearchPage />} />
            <Route path="runs/:runId" element={<RunLayout />}>
              <Route index element={<PipelinePage />} />
              <Route path="sources" element={<SourcesPage />} />
              <Route path="article" element={<ArticlePage />} />
              <Route path="fact-check" element={<FactCheckPage />} />
              <Route path="approval" element={<ApprovalPage />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </ToastProvider>
    </BrowserRouter>
  );
}
