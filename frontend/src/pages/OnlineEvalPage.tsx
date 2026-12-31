import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useAuth } from "../app/auth";
import { DataTable } from "../components/DataTable";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { StatusBadge } from "../components/StatusBadge";
import { api, teamKey } from "../services/api";
import type { Page } from "../types/api";

export function OnlineEvalPage() {
  const { team } = useAuth();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "online"),
    enabled: Boolean(team),
    queryFn: () =>
      api<
        Page<{
          id: string;
          external_trace_id: string;
          status: string;
          safety_failed: boolean;
          experiment_id?: string | null;
          variant?: string | null;
          created_at: string;
        }>
      >(`/api/v1/teams/${team?.team_id}/online-evaluations`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader
        title="Online Evaluations"
        subtitle="Sampled production traces pulled from each agent's Langfuse project and scored in Evalastra."
      />
      {!query.data?.items.length ? (
        <EmptyState
          title="No online evaluations yet"
          body="Enable Langfuse pull and online sampling on an agent, then wait for the worker poll (or trigger poll from the API)."
        />
      ) : (
        <DataTable
          columns={["Trace", "Status", "Safety", "Experiment", "Variant", "When"]}
          empty="None"
          rows={query.data.items.map((item) => [
            <span key={item.id} className="font-mono text-xs">{item.external_trace_id.slice(0, 12)}</span>,
            <StatusBadge key={`${item.id}-s`} status={item.status} />,
            item.safety_failed ? "Failed" : "OK",
            item.experiment_id || "—",
            item.variant || "—",
            new Date(item.created_at).toLocaleString(),
          ])}
        />
      )}
      <p className="mt-4 text-sm text-muted">
        Configure pull credentials on <Link className="text-brand" to="/agents">Agents</Link>. Team Integrations Langfuse stays export-only.
      </p>
    </div>
  );
}
