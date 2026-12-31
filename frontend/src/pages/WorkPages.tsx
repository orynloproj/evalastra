import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../app/auth";
import { DataTable } from "../components/DataTable";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { ReportSummary } from "../components/ReportSummary";
import { StatusBadge } from "../components/StatusBadge";
import { TraceTimeline } from "../components/TraceTimeline";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Label, Select, TextArea } from "../components/ui/field";
import { api, ApiError, teamKey } from "../services/api";
import type { Page, Report } from "../types/api";

export function HITLApprovalCard({
  item,
  onDecide,
}: {
  item: { id: string; evaluation_name: string; pending_action: string; requested_at: string; approval_details: Record<string, unknown> };
  onDecide: (decision: string, payload?: string) => void;
}) {
  const [payload, setPayload] = useState("");
  return (
    <Card className="space-y-3 p-5">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">{item.pending_action || "Approval"}</h3>
        <StatusBadge status="waiting_for_human" />
      </div>
      <p className="text-sm text-muted">{item.evaluation_name} · {new Date(item.requested_at).toLocaleString()}</p>
      <pre className="overflow-auto rounded-xl bg-page p-3 text-xs">{JSON.stringify(item.approval_details, null, 2)}</pre>
      <TextArea placeholder="Modified payload JSON" value={payload} onChange={(event) => setPayload(event.target.value)} />
      <div className="flex gap-2">
        <Button onClick={() => onDecide("approve")}>Approve</Button>
        <Button variant="danger" onClick={() => onDecide("reject")}>Reject</Button>
        <Button variant="secondary" onClick={() => onDecide("modify", payload)}>Modify</Button>
      </div>
    </Card>
  );
}

export function HitlPage() {
  const { team } = useAuth();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "hitl"),
    enabled: Boolean(team),
    refetchInterval: 4000,
    queryFn: () => api<Page<{ id: string; evaluation_name: string; pending_action: string; requested_at: string; approval_details: Record<string, unknown> }>>(`/api/v1/teams/${team?.team_id}/hitl/pending`),
  });
  const decide = useMutation({
    mutationFn: (input: { id: string; decision: string; payload?: string }) =>
      api(`/api/v1/teams/${team?.team_id}/hitl/${input.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision: input.decision, modified_payload: input.payload ? JSON.parse(input.payload) : null, comment: "Recorded in Evalastra" }),
      }),
    onSuccess: async () => {
      toast.success("Decision recorded");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "hitl") });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Decision failed"),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="HITL review" subtitle="Approve, reject, or modify a paused agent. Decisions are audited." />
      {!query.data?.items.length ? <EmptyState title="No pending reviews" body="Manual HITL runs appear here until a reviewer resumes them." /> : (
        <div className="grid gap-4">
          {query.data.items.map((item) => (
            <HITLApprovalCard key={item.id} item={item} onDecide={(decision, payload) => decide.mutate({ id: item.id, decision, payload })} />
          ))}
        </div>
      )}
    </div>
  );
}

export function ReportsPage() {
  const { team } = useAuth();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "reports"),
    enabled: Boolean(team),
    queryFn: () => api<Page<{ id: string; evaluation_run_id: string; name?: string; overall_success_rate: number | null; release_gate: { passed: boolean } }>>(`/api/v1/teams/${team?.team_id}/reports`),
  });
  const [active, setActive] = useState<string>("");
  const report = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "report-view", active),
    enabled: Boolean(team && active),
    queryFn: () => api<Report>(`/api/v1/teams/${team?.team_id}/evaluations/${active}/report`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Reports" subtitle="Accuracy is computed by the backend." />
      {!query.data?.items.length ? <EmptyState title="No reports" body="Complete an evaluation to generate a report." /> : (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <div className="space-y-2">
            {query.data.items.map((item) => (
              <button key={item.id} className="w-full rounded-2xl border border-line bg-white p-4 text-left" onClick={() => setActive(item.evaluation_run_id)}>
                <p className="font-medium">{item.name || "Report"}</p>
                <StatusBadge status={item.release_gate?.passed ? "passed" : "failed"} />
              </button>
            ))}
          </div>
          <div>
            {report.data ? (
              <div className="space-y-4">
                <ReportSummary report={report.data} />
                <Link className="text-sm font-medium text-brand" to={`/evaluations/${active}`}>Open evaluation</Link>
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
                <ul className="list-disc pl-5 text-sm text-muted">{report.data.recommendations.map((item) => <li key={item}>{item}</li>)}</ul>
              </div>
            ) : <p className="text-sm text-muted">Select a report.</p>}
          </div>
        </div>
      )}
    </div>
  );
}

export function ExperimentComparison({ deltas }: { deltas: Record<string, number | null> }) {
  return (
    <div className="grid gap-3 md:grid-cols-3">
      {Object.entries(deltas).map(([key, value]) => (
        <Card key={key} className="p-4">
          <p className="text-xs uppercase text-muted">{key.replace(/_/g, " ")}</p>
          <p className={`mt-2 text-2xl font-semibold ${value !== null && value < 0 ? "text-danger" : "text-ok"}`}>{value === null ? "—" : value.toFixed(3)}</p>
        </Card>
      ))}
    </div>
  );
}

export function ExperimentsPage() {
  const { team } = useAuth();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "experiments"),
    enabled: Boolean(team),
    queryFn: () => api<Page<{ id: string; name: string; overall_success_rate: number | null; langfuse_sync_status: string }>>(`/api/v1/teams/${team?.team_id}/experiments`),
  });
  const [baseline, setBaseline] = useState("");
  const [candidate, setCandidate] = useState("");
  const comparison = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "compare", baseline, candidate),
    enabled: Boolean(team && baseline && candidate),
    queryFn: () => api<{ deltas: Record<string, number | null>; regressions: string[] }>(`/api/v1/teams/${team?.team_id}/experiments/compare?baseline_id=${baseline}&candidate_id=${candidate}`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Experiments" subtitle="Compare a baseline run with a candidate. Deltas come from stored reports." />
      {!query.data?.items.length ? <EmptyState title="No experiments" body="Name an evaluation as an experiment when you launch it." /> : (
        <>
          <DataTable columns={["Experiment", "Success", "Sync"]} empty="None" rows={query.data.items.map((item) => [item.name, String(item.overall_success_rate ?? "—"), <StatusBadge key={item.id} status={item.langfuse_sync_status || "local"} />])} />
          <Card className="mt-4 grid gap-3 p-4 md:grid-cols-2">
            <Select value={baseline} onChange={(event) => setBaseline(event.target.value)}><option value="">Baseline</option>{query.data.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</Select>
            <Select value={candidate} onChange={(event) => setCandidate(event.target.value)}><option value="">Candidate</option>{query.data.items.map((item) => <option key={`${item.id}-c`} value={item.id}>{item.name}</option>)}</Select>
          </Card>
          {comparison.data ? (
            <div className="mt-4 space-y-3">
              <ExperimentComparison deltas={comparison.data.deltas} />
              <p className="text-sm text-muted">Regressions: {comparison.data.regressions.join(", ") || "none"}</p>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

export function TracesPage() {
  const { team } = useAuth();
  const [params] = useSearchParams();
  const caseFromUrl = params.get("case") ?? "";
  const [active, setActive] = useState(caseFromUrl);
  useEffect(() => {
    if (caseFromUrl) setActive(caseFromUrl);
  }, [caseFromUrl]);
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "traces"),
    enabled: Boolean(team),
    queryFn: () => api<Page<{ id: string; trace_id: string; status: string; latency_ms: number | null; evaluation_run_id: string }>>(`/api/v1/teams/${team?.team_id}/traces?limit=100`),
  });
  const detail = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "trace", active),
    enabled: Boolean(team && active),
    queryFn: () =>
      api<{
        source: string;
        status: string;
        trace_id: string;
        langfuse_pull_status?: string;
        trajectory?: import("../types/api").Trajectory | null;
        turns: Array<{
          turn_index: number;
          status: string;
          latency_ms: number | null;
          normalized_response: string | null;
          request: unknown;
          response: unknown;
          error_message: string | null;
        }>;
        scores: Array<{ evaluator_key: string; status: string; reason: string; evidence?: unknown }>;
      }>(`/api/v1/teams/${team?.team_id}/traces/${active}`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Traces" subtitle="Local turns plus agent Langfuse trajectory steps when pull is configured." />
      {!query.data?.items.length && !active ? <EmptyState title="No traces" body="Traces are created when a case executes." /> : (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <div className="space-y-2">
            {(query.data?.items ?? []).map((item) => (
              <button
                key={item.id}
                className={`w-full rounded-xl border bg-white p-3 text-left text-sm ${item.id === active ? "border-brand" : "border-line"}`}
                onClick={() => setActive(item.id)}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs">{item.trace_id.slice(0, 10)}</span>
                  <StatusBadge status={item.status} />
                </div>
              </button>
            ))}
          </div>
          <div>
            {detail.data ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-3">
                  <StatusBadge status={detail.data.status} />
                  <p className="text-xs uppercase text-muted">Source: {detail.data.source}</p>
                  <p className="font-mono text-xs text-muted">{detail.data.trace_id}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="secondary"
                    onClick={async () => {
                      await api(`/api/v1/teams/${team?.team_id}/feedback`, {
                        method: "POST",
                        body: JSON.stringify({ target_type: "case_execution", target_id: active, rating: 1, label: "thumbs_up" }),
                      });
                      toast.success("Feedback recorded");
                    }}
                  >
                    Thumbs up
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={async () => {
                      await api(`/api/v1/teams/${team?.team_id}/feedback`, {
                        method: "POST",
                        body: JSON.stringify({ target_type: "case_execution", target_id: active, rating: -1, label: "thumbs_down" }),
                      });
                      toast.success("Feedback recorded");
                    }}
                  >
                    Thumbs down
                  </Button>
                </div>
                <TraceTimeline
                  turns={detail.data.turns}
                  trajectory={detail.data.trajectory}
                  langfusePullStatus={detail.data.langfuse_pull_status}
                />
                <DataTable
                  columns={["Evaluator", "Status", "Reason", "Evidence"]}
                  empty="No scores"
                  rows={detail.data.scores.map((score) => [
                    score.evaluator_key,
                    score.status,
                    score.reason,
                    score.evidence ? JSON.stringify(score.evidence) : "—",
                  ])}
                />
              </div>
            ) : <p className="text-sm text-muted">Select a trace.</p>}
          </div>
        </div>
      )}
    </div>
  );
}

export function EvaluatorSelector({ items, selected, onToggle }: { items: Array<{ key: string; name: string }>; selected: string[]; onToggle: (key: string) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {items.map((item) => (
        <button key={item.key} type="button" className={`rounded-full px-3 py-1 text-xs ${selected.includes(item.key) ? "bg-brand text-white" : "bg-soft text-ink"}`} onClick={() => onToggle(item.key)}>
          {item.name}
        </button>
      ))}
    </div>
  );
}

export function EvaluatorsPage() {
  const { team } = useAuth();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "evaluators"),
    enabled: Boolean(team),
    queryFn: () => api<Page<{ key: string; name: string; kind: string; description: string; config: Record<string, unknown> }>>(`/api/v1/teams/${team?.team_id}/evaluators`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Evaluators" subtitle="Deterministic checks always run. LLM judges stay unscored until a provider is configured." />
      <div className="grid gap-3">
        {query.data?.items.map((item) => (
          <Card key={item.key} className="p-4">
            <div className="flex items-center justify-between">
              <h3 className="font-medium">{item.name}</h3>
              <StatusBadge status={item.kind} />
            </div>
            <p className="mt-1 text-sm text-muted">{item.description}</p>
            <Button className="mt-3" variant="secondary" onClick={async () => {
              const threshold = window.prompt("Threshold or tolerance", "0.8");
              if (!threshold) return;
              await api(`/api/v1/teams/${team?.team_id}/evaluators/${item.key}`, { method: "PUT", body: JSON.stringify({ config: { ...item.config, threshold: Number(threshold) } }) });
              toast.success("Evaluator updated");
              await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "evaluators") });
            }}>Update threshold</Button>
          </Card>
        ))}
      </div>
    </div>
  );
}

export function AnnotationsPage() {
  const { team } = useAuth();
  const client = useQueryClient();
  const [comment, setComment] = useState("");
  const [target, setTarget] = useState("");
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "annotations"),
    enabled: Boolean(team),
    queryFn: () => api<Page<{ id: string; comment: string; label: string; score: number | null; sync_status: string }>>(`/api/v1/teams/${team?.team_id}/annotations`),
  });
  return (
    <div>
      <PageHeader title="Annotations" subtitle="Human scores are stored locally and synced to Langfuse when configured." />
      <Card className="mb-4 grid gap-3 p-4 md:grid-cols-3">
        <Input placeholder="Target id" value={target} onChange={(event) => setTarget(event.target.value)} />
        <Input placeholder="Comment" value={comment} onChange={(event) => setComment(event.target.value)} />
        <Button onClick={async () => {
          try {
            await api(`/api/v1/teams/${team?.team_id}/annotations`, { method: "POST", body: JSON.stringify({ target_type: "case_execution", target_id: target, score: 1, label: "human", comment }) });
            toast.success("Annotation saved");
            setComment("");
            await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "annotations") });
          } catch (error) {
            toast.error(error instanceof ApiError ? error.message : "Could not save");
          }
        }}>Save annotation</Button>
      </Card>
      {query.isLoading ? <LoadingSkeleton /> : (
        <DataTable columns={["Comment", "Score", "Sync"]} empty="No annotations" rows={(query.data?.items ?? []).map((item) => [item.comment, String(item.score ?? "—"), <StatusBadge key={item.id} status={item.sync_status} />])} />
      )}
    </div>
  );
}

export function MembersPage() {
  const { team } = useAuth();
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("developer");
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "members"),
    enabled: Boolean(team),
    queryFn: () => api<Page<{ user_id: string; full_name: string; email: string; role: string }>>(`/api/v1/teams/${team?.team_id}/members`),
  });
  const invites = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "invites"),
    enabled: Boolean(team),
    queryFn: () => api<Page<{ id: string; email: string; role: string; status: string }>>(`/api/v1/teams/${team?.team_id}/invitations`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Team members" subtitle={`${team?.team_name} roles are enforced by the API.`} />
      <Card className="mb-4 flex flex-wrap gap-2 p-4">
        <Input placeholder="Email" value={email} onChange={(event) => setEmail(event.target.value)} />
        <Select value={role} onChange={(event) => setRole(event.target.value)}>
          {["team_admin", "agent_owner", "developer", "reviewer", "viewer"].map((item) => <option key={item}>{item}</option>)}
        </Select>
        <Button onClick={async () => {
          try {
            const invite = await api<{ token: string }>(`/api/v1/teams/${team?.team_id}/invitations`, { method: "POST", body: JSON.stringify({ email, role }) });
            toast.success(`Invitation token ${invite.token}`);
            await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "invites") });
          } catch (error) {
            toast.error(error instanceof ApiError ? error.message : "Invite failed");
          }
        }}>Invite</Button>
      </Card>
      <DataTable columns={["Name", "Email", "Role"]} empty="No members" rows={(query.data?.items ?? []).map((item) => [item.full_name, item.email, item.role])} />
      <h2 className="mb-3 mt-6 text-lg font-semibold">Invitations</h2>
      <DataTable columns={["Email", "Role", "Status"]} empty="No invitations" rows={(invites.data?.items ?? []).map((item) => [item.email, item.role, item.status])} />
    </div>
  );
}

export function SettingsPage() {
  const { team } = useAuth();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "settings"),
    enabled: Boolean(team),
    queryFn: () => api<{ settings: { retention_days?: number } }>(`/api/v1/teams/${team?.team_id}/settings`),
  });
  const [days, setDays] = useState("90");
  return (
    <div>
      <PageHeader title="Team settings" subtitle="Retention applies to future purge operations." />
      {query.isLoading ? <LoadingSkeleton /> : (
        <Card className="max-w-lg space-y-3 p-5">
          <p className="text-sm text-muted">Current retention: {query.data?.settings.retention_days ?? "—"} days</p>
          <div><Label>Retention days</Label><Input value={days} onChange={(event) => setDays(event.target.value)} /></div>
          <Button onClick={async () => {
            await api(`/api/v1/teams/${team?.team_id}/settings`, { method: "PATCH", body: JSON.stringify({ settings: { retention_days: Number(days) } }) });
            toast.success("Settings saved");
          }}>Save</Button>
        </Card>
      )}
    </div>
  );
}

export function OrganizationPage() {
  const { team } = useAuth();
  const query = useQuery({
    queryKey: ["org", team?.organization_id],
    enabled: Boolean(team),
    queryFn: () => api<{ name: string; slug: string; is_demo: boolean }>(`/api/v1/organizations/${team?.organization_id}`),
  });
  const [name, setName] = useState("");
  if (query.isLoading) return <LoadingSkeleton />;
  if (query.isError) return <p className="text-sm text-danger">You cannot view this organization.</p>;
  return (
    <div>
      <PageHeader title="Organization settings" subtitle={query.data?.slug} />
      <Card className="max-w-lg space-y-3 p-5">
        <p className="text-sm">{query.data?.name} {query.data?.is_demo ? "(demo)" : ""}</p>
        <Input placeholder="New name" value={name} onChange={(event) => setName(event.target.value)} />
        <Button onClick={async () => {
          try {
            await api(`/api/v1/organizations/${team?.organization_id}`, { method: "PATCH", body: JSON.stringify({ name }) });
            toast.success("Organization updated");
          } catch (error) {
            toast.error(error instanceof ApiError ? error.message : "Update failed");
          }
        }}>Save</Button>
      </Card>
    </div>
  );
}

export function IntegrationsPage() {
  const { team } = useAuth();
  const langfuse = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "langfuse"),
    enabled: Boolean(team),
    queryFn: () =>
      api<{
        enabled: boolean;
        configured: boolean;
        host: string;
        project_name: string;
        last_error?: string | null;
        mode?: string;
        description?: string;
        outbox_pending?: number;
      }>(`/api/v1/teams/${team?.team_id}/integrations/langfuse`),
  });
  const [host, setHost] = useState("");
  const [publicKey, setPublicKey] = useState("");
  const [secret, setSecret] = useState("");
  const [model, setModel] = useState("gpt-4o-mini");
  const [apiKey, setApiKey] = useState("");
  return (
    <div>
      <PageHeader title="Integrations" subtitle="Team Langfuse is export-only (push). Configure agent Langfuse pull on each agent." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">Langfuse export (push only)</h2>
          <p className="text-sm text-muted">{langfuse.data?.description || "Exports Evalastra results. Does not import production traces."}</p>
          <p className="text-sm text-muted">{langfuse.data?.configured ? "Configured" : "Not configured"} · {langfuse.data?.enabled ? "enabled" : "disabled"} · outbox pending: {langfuse.data?.outbox_pending ?? 0}</p>
          {langfuse.data?.last_error ? <p className="text-xs text-danger">{langfuse.data.last_error}</p> : null}
          <Input placeholder="Host" value={host} onChange={(event) => setHost(event.target.value)} />
          <Input placeholder="Public key" value={publicKey} onChange={(event) => setPublicKey(event.target.value)} />
          <Input placeholder="Secret key" type="password" value={secret} onChange={(event) => setSecret(event.target.value)} />
          <div className="flex flex-wrap gap-2">
            <Button onClick={async () => {
              await api(`/api/v1/teams/${team?.team_id}/integrations/langfuse`, { method: "PUT", body: JSON.stringify({ host, public_key: publicKey, secret_key: secret, project_name: team?.team_name, enabled: true }) });
              toast.success("Langfuse export settings saved");
              setSecret("");
            }}>Save Langfuse export</Button>
            <Button variant="secondary" onClick={async () => {
              const result = await api<{ processed: number }>(`/api/v1/teams/${team?.team_id}/integrations/langfuse/retry-outbox`, { method: "POST" });
              toast.success(`Retried outbox · processed ${result.processed}`);
            }}>Retry outbox</Button>
          </div>
        </Card>
        <Card className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">LLM judge</h2>
          <p className="text-sm text-muted">Without a key, semantic evaluators are stored as unscored.</p>
          <Input placeholder="Model" value={model} onChange={(event) => setModel(event.target.value)} />
          <Input placeholder="API key" type="password" value={apiKey} onChange={(event) => setApiKey(event.target.value)} />
          <Button onClick={async () => {
            await api(`/api/v1/teams/${team?.team_id}/integrations/judge`, { method: "PUT", body: JSON.stringify({ model, api_key: apiKey }) });
            toast.success("Judge settings saved");
            setApiKey("");
          }}>Save judge</Button>
        </Card>
      </div>
      <p className="mt-4 text-sm"><Link className="text-brand" to="/reports">Review local reports</Link></p>
    </div>
  );
}

export function AgentCard({ name, description }: { name: string; description: string }) {
  return <Card className="p-4"><h3 className="font-medium">{name}</h3><p className="text-sm text-muted">{description}</p></Card>;
}

export function DatasetCard({ name, status }: { name: string; status: string }) {
  return <Card className="p-4"><h3 className="font-medium">{name}</h3><StatusBadge status={status} /></Card>;
}
