import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { AppShell } from "../components/layout/AppShell";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { AgentDetailPage, AgentEditPage, AgentWizardPage, AgentsPage } from "../pages/AgentsPage";
import { DashboardPage } from "../pages/DashboardPage";
import { EvaluationDetailPage, EvaluationsPage, LaunchEvaluationPage } from "../pages/EvaluationsPage";
import { LoginPage } from "../pages/LoginPage";
import { SuitesPage } from "../pages/SuitesPage";
import { EvalPlansPage } from "../pages/EvalPlansPage";
import { LeaderboardsPage } from "../pages/LeaderboardsPage";
import { OnlineEvalPage } from "../pages/OnlineEvalPage";
import {
  AnnotationsPage,
  EvaluatorsPage,
  ExperimentsPage,
  HitlPage,
  IntegrationsPage,
  MembersPage,
  OrganizationPage,
  ReportsPage,
  SettingsPage,
  TracesPage,
} from "../pages/WorkPages";

function Protected() {
  const { me, loading, tokenMissing } = useGuard();
  if (tokenMissing) return <Navigate to="/login" replace />;
  if (loading || !me) return <div className="p-8"><LoadingSkeleton /></div>;
  return <AppShell />;
}

function useGuard() {
  const auth = useAuth();
  return { ...auth, tokenMissing: !auth.loading && !auth.me && !localStorage.getItem("evalastra.access") };
}

export function AppRouter() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<Protected />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/agents/new" element={<AgentWizardPage />} />
        <Route path="/agents/:id/edit" element={<AgentEditPage />} />
        <Route path="/agents/:id" element={<AgentDetailPage />} />
        <Route path="/suites" element={<SuitesPage />} />
        <Route path="/evaluators" element={<EvaluatorsPage />} />
        <Route path="/evaluations" element={<EvaluationsPage />} />
        <Route path="/evaluations/new" element={<LaunchEvaluationPage />} />
        <Route path="/evaluations/:id" element={<EvaluationDetailPage />} />
        <Route path="/hitl" element={<HitlPage />} />
        <Route path="/online" element={<OnlineEvalPage />} />
        <Route path="/experiments" element={<ExperimentsPage />} />
        <Route path="/traces" element={<TracesPage />} />
        <Route path="/annotations" element={<AnnotationsPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/leaderboards" element={<LeaderboardsPage />} />
        <Route path="/eval-plans" element={<EvalPlansPage />} />
        <Route path="/members" element={<MembersPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/organization" element={<OrganizationPage />} />
        <Route path="/integrations" element={<IntegrationsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
