import { useQuery } from "@tanstack/react-query";
import { Bot, ClipboardList, ShieldAlert, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "../app/auth";
import { AccuracyChart } from "../components/AccuracyChart";
import { DataTable } from "../components/DataTable";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/layout/AppShell";
import { StatusBadge } from "../components/StatusBadge";
import { Card } from "../components/ui/card";
import { percent } from "../lib/utils";
import { api, teamKey } from "../services/api";

interface Summary {
  agents: number;
  test_suites: number;
  overall_accuracy: number | null;
  hitl_pending: number;
  evaluation_failures: number;
  online_sampled_24h?: number;
  online_safety_fails_24h?: number;
  online_fail_rate?: number | null;
  recent_evaluations: Array<{ id: string; name: string; status: string; created_at: string }>;
  recent_activity: Array<{ id: string; action: string; resource_type: string; created_at: string }>;
}

export function DashboardPage() {
  const { team } = useAuth();
  const teamId = team?.team_id ?? null;
  const summary = useQuery({
    queryKey: teamKey(teamId, "dashboard"),
    enabled: Boolean(teamId),
    queryFn: () => api<Summary>(`/api/v1/teams/${teamId}/dashboard/summary`),
  });
  const trends = useQuery({
    queryKey: teamKey(teamId, "trends"),
    enabled: Boolean(teamId),
    queryFn: () => api<{ items: Array<{ name?: string; overall_success_rate: number | null; at: string }> }>(`/api/v1/teams/${teamId}/dashboard/trends`),
  });
  if (summary.isLoading) return <LoadingSkeleton />;
  if (summary.isError) return <p className="text-sm text-danger">Dashboard data could not be loaded.</p>;
  const data = summary.data;
  if (!data) return null;
  return (
    <div>
      <PageHeader title="Dashboard" subtitle={`${team?.team_name} · ${team?.organization_name}`} />
      <div className="mb-6 rounded-3xl bg-gradient-to-r from-navy to-brand p-6 text-white">
        <p className="text-sm text-blue-100">Workspace accuracy</p>
        <p className="mt-2 text-4xl font-semibold">{percent(data.overall_accuracy)}</p>
        <p className="mt-2 max-w-xl text-sm text-blue-100">Calculated from stored evaluation reports. Incomplete runs are not treated as passes.</p>
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <MetricCard label="Agents" value={String(data.agents)} icon={<Bot size={18} />} />
        <MetricCard label="Test suites" value={String(data.test_suites)} icon={<ClipboardList size={18} />} />
        <MetricCard label="Failures" value={String(data.evaluation_failures)} icon={<ShieldAlert size={18} />} />
        <MetricCard label="HITL pending" value={String(data.hitl_pending)} hint="Awaiting a reviewer" icon={<Sparkles size={18} />} />
        <MetricCard label="Online samples (24h)" value={String(data.online_sampled_24h ?? 0)} hint="From agent Langfuse pull" icon={<Sparkles size={18} />} />
        <MetricCard label="Online safety fails" value={String(data.online_safety_fails_24h ?? 0)} hint={data.online_fail_rate != null ? `Rate ${percent(data.online_fail_rate)}` : undefined} icon={<ShieldAlert size={18} />} />
      </div>
      <div className="mt-6 grid gap-4 lg:grid-cols-5">
        <Card className="p-5 lg:col-span-3">
          <h2 className="text-lg font-semibold">Accuracy trend</h2>
          <AccuracyChart
            points={(trends.data?.items ?? []).map((item) => ({
              name: new Date(item.at).toLocaleDateString(),
              accuracy: item.overall_success_rate,
            }))}
          />
        </Card>
        <Card className="p-5 lg:col-span-2">
          <h2 className="text-lg font-semibold">Recent activity</h2>
          <ul className="mt-4 space-y-3">
            {data.recent_activity.length === 0 ? <li className="text-sm text-muted">No activity yet.</li> : null}
            {data.recent_activity.map((item) => (
              <li key={item.id} className="text-sm">
                <span className="font-medium">{item.action}</span>
                <span className="text-muted"> · {item.resource_type}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <div className="mt-6">
        <DataTable
          columns={["Evaluation", "Status", "Created"]}
          empty="No evaluations yet."
          rows={data.recent_evaluations.map((item) => [
            <Link key={item.id} className="font-medium text-brand" to={`/evaluations/${item.id}`}>
              {item.name}
            </Link>,
            <StatusBadge key={`${item.id}-s`} status={item.status} />,
            new Date(item.created_at).toLocaleString(),
          ])}
        />
      </div>
    </div>
  );
}
