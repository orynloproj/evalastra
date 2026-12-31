import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../app/auth";
import { DataTable } from "../components/DataTable";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { percent } from "../lib/utils";
import { api, teamKey } from "../services/api";

export function LeaderboardsPage() {
  const { team } = useAuth();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "leaderboards"),
    enabled: Boolean(team),
    queryFn: () =>
      api<{
        items: Array<{
          agent_version_id: string;
          runs: number;
          avg_success_rate: number | null;
          avg_latency_ms: number | null;
        }>;
      }>(`/api/v1/teams/${team?.team_id}/leaderboards`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Leaderboards" subtitle="Agent versions ranked by average offline report success." />
      {!query.data?.items.length ? (
        <EmptyState title="No leaderboard data" body="Complete evaluation runs to populate rankings." />
      ) : (
        <DataTable
          columns={["Agent version", "Runs", "Avg success", "Avg latency"]}
          empty="None"
          rows={query.data.items.map((item) => [
            <span key={item.agent_version_id} className="font-mono text-xs">{item.agent_version_id.slice(0, 8)}</span>,
            String(item.runs),
            percent(item.avg_success_rate),
            item.avg_latency_ms != null ? `${item.avg_latency_ms} ms` : "—",
          ])}
        />
      )}
    </div>
  );
}
