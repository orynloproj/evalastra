import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../app/auth";
import { DataTable } from "../components/DataTable";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { ReportSummary } from "../components/ReportSummary";
import { StatusBadge } from "../components/StatusBadge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Label, Select } from "../components/ui/field";
import { api, ApiError, teamKey } from "../services/api";
import type { AgentSummary, EvaluationSummary, Page, Report, SuiteSummary } from "../types/api";

export function EvaluationProgress({ completed, total }: { completed: number; total: number }) {
  const width = total === 0 ? 0 : Math.round((completed / total) * 100);
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs text-muted"><span>Progress</span><span>{completed}/{total}</span></div>
      <div className="h-2 rounded-full bg-soft"><div className="h-2 rounded-full bg-brand" style={{ width: `${width}%` }} /></div>
    </div>
  );
}

export function EvaluationsPage() {
  const { team } = useAuth();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "evaluations"),
    enabled: Boolean(team),
    queryFn: () => api<Page<EvaluationSummary>>(`/api/v1/teams/${team?.team_id}/evaluations`),
    refetchInterval: 4000,
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Evaluations" subtitle="Live runs against registered agents." action={<Link to="/evaluations/new"><Button>Launch evaluation</Button></Link>} />
      {!query.data?.items.length ? <EmptyState title="No evaluations" body="Launch a run to execute the selected dataset." /> : (
        <DataTable
          columns={["Name", "Status", "Source", "Sync"]}
          empty="No evaluations"
          rows={query.data.items.map((item) => [
            <Link key={item.id} className="font-medium text-brand" to={`/evaluations/${item.id}`}>{item.name}</Link>,
            <StatusBadge key={`${item.id}-s`} status={item.status} />,
            item.is_demo ? "Demo history" : "Live run",
            <StatusBadge key={`${item.id}-l`} status={item.langfuse_sync_status || "local"} />,
          ])}
        />
      )}
    </div>
  );
}

export function LaunchEvaluationPage() {
  const { team } = useAuth();
  const navigate = useNavigate();
  const agents = useQuery({ queryKey: teamKey(team?.team_id ?? null, "agents", ""), enabled: Boolean(team), queryFn: () => api<Page<AgentSummary>>(`/api/v1/teams/${team?.team_id}/agents`) });
  const suites = useQuery({ queryKey: teamKey(team?.team_id ?? null, "suites"), enabled: Boolean(team), queryFn: () => api<Page<SuiteSummary>>(`/api/v1/teams/${team?.team_id}/suites`) });
  const evaluators = useQuery({ queryKey: teamKey(team?.team_id ?? null, "evaluators"), enabled: Boolean(team), queryFn: () => api<Page<{ key: string; name: string }>>(`/api/v1/teams/${team?.team_id}/evaluators`) });
  const [name, setName] = useState("Nightly regression");
  const [agentVersionId, setAgentVersionId] = useState("");
  const [datasetVersionId, setDatasetVersionId] = useState("");
  const [selected, setSelected] = useState<string[]>(["exact_match"]);
  const [concurrency, setConcurrency] = useState(2);
  const [timeout, setTimeoutSeconds] = useState(30);
  const [repetitions, setRepetitions] = useState(1);
  return (
    <div>
      <PageHeader title="Launch evaluation" subtitle="Choose an agent version, a published dataset, and evaluators." />
      <Card className="grid gap-4 p-6 md:grid-cols-2">
        <div><Label>Name</Label><Input aria-label="Name" value={name} onChange={(event) => setName(event.target.value)} /></div>
        <div>
          <Label>Agent version</Label>
          <Select aria-label="Agent version" value={agentVersionId} onChange={(event) => setAgentVersionId(event.target.value)}>
            <option value="">Select</option>
            {agents.data?.items.map((agent) => agent.latest_version ? <option key={agent.latest_version.id} value={agent.latest_version.id}>{agent.name} {agent.latest_version.version}</option> : null)}
          </Select>
        </div>
        <div>
          <Label>Dataset version</Label>
          <Select aria-label="Dataset version" value={datasetVersionId} onChange={(event) => setDatasetVersionId(event.target.value)}>
            <option value="">Select</option>
            {suites.data?.items.map((suite) => suite.dataset_version_id ? <option key={suite.id} value={suite.dataset_version_id}>{suite.name}</option> : null)}
          </Select>
        </div>
        <div><Label>Concurrency</Label><Input type="number" value={concurrency} onChange={(event) => setConcurrency(Number(event.target.value))} /></div>
        <div><Label>Timeout</Label><Input type="number" value={timeout} onChange={(event) => setTimeoutSeconds(Number(event.target.value))} /></div>
        <div><Label>Repetitions</Label><Input type="number" value={repetitions} onChange={(event) => setRepetitions(Number(event.target.value))} /></div>
        <div className="md:col-span-2">
          <Label>Evaluators</Label>
          <div className="flex flex-wrap gap-2">
            {evaluators.data?.items.map((item) => (
              <label key={item.key} className="rounded-full border border-line px-3 py-1 text-xs">
                <input className="mr-2" type="checkbox" checked={selected.includes(item.key)} onChange={() => setSelected((current) => current.includes(item.key) ? current.filter((key) => key !== item.key) : [...current, item.key])} />
                {item.name}
              </label>
            ))}
          </div>
        </div>
        <Button onClick={async () => {
          try {
            const run = await api<{ id: string }>(`/api/v1/teams/${team?.team_id}/evaluations`, {
              method: "POST",
              body: JSON.stringify({ name, agent_version_id: agentVersionId, dataset_version_id: datasetVersionId, evaluator_keys: selected, concurrency, timeout_seconds: timeout, repetitions, thresholds: { min_overall_success: 0.8 } }),
            });
            toast.success("Evaluation started");
            navigate(`/evaluations/${run.id}`);
          } catch (error) {
            toast.error(error instanceof ApiError ? error.message : "Could not start");
          }
        }}>Run evaluation</Button>
      </Card>
    </div>
  );
}

export function EvaluationDetailPage() {
  const { id = "" } = useParams();
  const { team } = useAuth();
  const run = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "evaluation", id),
    enabled: Boolean(team && id),
    refetchInterval: 3000,
    queryFn: () => api<{ name: string; status: string; progress: { completed: number; total: number }; langfuse_sync_status: string }>(`/api/v1/teams/${team?.team_id}/evaluations/${id}`),
  });
  const report = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "report", id),
    enabled: Boolean(team && run.data?.status === "completed"),
    queryFn: () => api<Report>(`/api/v1/teams/${team?.team_id}/evaluations/${id}/report`),
  });
  const cases = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "evaluation-cases", id),
    enabled: Boolean(team && id),
    refetchInterval: run.data?.status === "running" || run.data?.status === "waiting_for_human" ? 3000 : false,
    queryFn: () =>
      api<Page<{ id: string; name: string; case_type: string; status: string; latency_ms: number | null; error_message: string | null }>>(
        `/api/v1/teams/${team?.team_id}/evaluations/${id}/cases`,
      ),
  });
  if (run.isLoading) return <LoadingSkeleton />;
  if (!run.data) return <EmptyState title="Run not found" body="This evaluation is not available for the active team." />;
  return (
    <div className="space-y-4">
      <PageHeader title={run.data.name} subtitle="Polling the execution API for progress." action={<StatusBadge status={run.data.status} />} />
      <Card className="space-y-3 p-5">
        <EvaluationProgress completed={run.data.progress.completed} total={run.data.progress.total} />
        <p className="text-xs text-muted">Langfuse sync: {run.data.langfuse_sync_status}. Local results remain available when sync is pending.</p>
        {run.data.status === "running" || run.data.status === "waiting_for_human" ? (
          <Button variant="secondary" onClick={async () => {
            await api(`/api/v1/teams/${team?.team_id}/evaluations/${id}/cancel`, { method: "POST" });
            toast.success("Cancellation requested");
          }}>Cancel run</Button>
        ) : null}
      </Card>
      {report.data ? <ReportSummary report={report.data} /> : <p className="text-sm text-muted">The report appears after every scheduled case reaches a terminal state.</p>}
      <Card className="space-y-3 p-5">
        <h2 className="text-lg font-semibold">Cases</h2>
        <p className="text-sm text-muted">Open a case to see the agent request, response, and evaluator reasons.</p>
        <DataTable
          columns={["Case", "Type", "Status", "Error", "Trace"]}
          empty="No cases yet."
          rows={(cases.data?.items ?? []).map((item) => [
            item.name,
            item.case_type,
            <StatusBadge key={`${item.id}-status`} status={item.status} />,
            item.error_message || "—",
            <Link key={`${item.id}-trace`} className="font-medium text-brand" to={`/traces?case=${item.id}`}>
              View request/response
            </Link>,
          ])}
        />
      </Card>
      {report.data?.failed_cases?.length ? (
        <Card className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">Failed cases</h2>
          <DataTable
            columns={["Case", "Type", "Status", "Error", "Trace"]}
            empty="No failed cases"
            rows={report.data.failed_cases.map((item) => [
              item.name ?? "",
              item.case_type ?? "",
              item.status ?? "",
              item.error_message || "—",
              item.case_execution_id ? (
                <Link key={item.case_execution_id} className="font-medium text-brand" to={`/traces?case=${item.case_execution_id}`}>
                  View request/response
                </Link>
              ) : (
                "—"
              ),
            ])}
          />
        </Card>
      ) : null}
    </div>
  );
}
