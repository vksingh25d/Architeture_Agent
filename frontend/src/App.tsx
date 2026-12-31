import { CssBaseline, ThemeProvider } from '@mui/material';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { lazy, Suspense, useMemo, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import AppLayout from './components/AppLayout';
import { Loading } from './components/common';
import { entraEnabled, msal } from './auth/msal';
import { useAuth } from './store/auth';
import { useUi } from './store/ui';
import { makeTheme } from './theme';
import NotFoundPage from './pages/NotFoundPage';
import LoginPage from './pages/LoginPage';

const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const ArchitecturesPage = lazy(() => import('./pages/ArchitecturesPage'));
const SubmitArchitecturePage = lazy(() => import('./pages/SubmitArchitecturePage'));
const ArchitectureDetailPage = lazy(() => import('./pages/ArchitectureDetailPage'));
const EvaluationsPage = lazy(() => import('./pages/EvaluationsPage'));
const EvaluationPage = lazy(() => import('./pages/EvaluationPage'));
const ComparePage = lazy(() => import('./pages/ComparePage'));
const ReviewsPage = lazy(() => import('./pages/ReviewsPage'));
const WaiversPage = lazy(() => import('./pages/WaiversPage'));
const ReportsPage = lazy(() => import('./pages/ReportsPage'));
const AuditPage = lazy(() => import('./pages/AuditPage'));
const TemplatesPage = lazy(() => import('./pages/TemplatesPage'));
const StandardsPage = lazy(() => import('./pages/StandardsPage'));
const KnowledgePage = lazy(() => import('./pages/KnowledgePage'));
const RulesPage = lazy(() => import('./pages/RulesPage'));
const AgentsPage = lazy(() => import('./pages/AgentsPage'));
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'));
const AdminPage = lazy(() => import('./pages/AdminPage'));
const HelpPage = lazy(() => import('./pages/HelpPage'));

export const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

function RequireAuth({ children }: { children: ReactNode }) {
  const token = useAuth((s) => s.token);
  const signedIn = entraEnabled ? (msal?.getAllAccounts().length ?? 0) > 0 && !!useAuth.getState().user : !!token;
  return signedIn ? <>{children}</> : <Navigate to="/login" replace />;
}

export function AppRoutes() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
          <Route index element={<DashboardPage />} />
          <Route path="architectures" element={<ArchitecturesPage />} />
          <Route path="architectures/new" element={<SubmitArchitecturePage />} />
          <Route path="architectures/:id" element={<ArchitectureDetailPage />} />
          <Route path="evaluations" element={<EvaluationsPage />} />
          <Route path="evaluations/:id" element={<EvaluationPage />} />
          <Route path="compare" element={<ComparePage />} />
          <Route path="reviews" element={<ReviewsPage />} />
          <Route path="waivers" element={<WaiversPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="templates" element={<TemplatesPage />} />
          <Route path="standards" element={<StandardsPage />} />
          <Route path="knowledge" element={<KnowledgePage />} />
          <Route path="rules" element={<RulesPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="notifications" element={<NotificationsPage />} />
          <Route path="admin" element={<AdminPage />} />
          <Route path="help" element={<HelpPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </Suspense>
  );
}

export default function App() {
  const mode = useUi((s) => s.mode);
  const theme = useMemo(() => makeTheme(mode), [mode]);
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
