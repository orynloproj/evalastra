import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { useAuth } from "../app/auth";
import { DataTable } from "../components/DataTable";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Label } from "../components/ui/field";
import { api, ApiError, teamKey } from "../services/api";

export function EvalPlansPage() {
  const { team } = useAuth();
  const client = useQueryClient();
  const [name, setName] = useState("default-plan");
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "eval-plans"),
    enabled: Boolean(team),
    queryFn: () =>
      api<{ items: Array<{ id: string; name: string; version: number; evaluator_keys: string[] }> }>(
        `/api/v1/teams/${team?.team_id}/eval-plans`,
      ),
  });
  const create = useMutation({
    mutationFn: () =>
      api(`/api/v1/teams/${team?.team_id}/eval-plans`, {
        method: "POST",
        body: JSON.stringify({
          name,
          evaluator_keys: ["exact_match", "response_latency", "step_budget"],
          scoring_plan: { critical_any_fail: true },
          thresholds: { min_overall_success: 0.8 },
        }),
      }),
    onSuccess: async () => {
      toast.success("Eval plan created");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "eval-plans") });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Create failed"),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Eval Plans" subtitle="Reusable offline/online evaluation configurations for UI, CLI, and CI." />
      <Card className="mb-6 space-y-3 p-5">
        <div><Label>Name</Label><Input value={name} onChange={(event) => setName(event.target.value)} /></div>
        <Button onClick={() => create.mutate()} disabled={create.isPending}>Create plan</Button>
      </Card>
      {!query.data?.items.length ? (
        <EmptyState title="No eval plans" body="Create a plan to pin dataset slice, metrics, and thresholds." />
      ) : (
        <DataTable
          columns={["Name", "Version", "Evaluators"]}
          empty="None"
          rows={query.data.items.map((item) => [item.name, String(item.version), item.evaluator_keys.join(", ")])}
        />
      )}
    </div>
  );
}
