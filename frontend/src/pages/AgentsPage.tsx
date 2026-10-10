import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useEffect } from "react";
import { toast } from "sonner";
import { useAuth } from "../app/auth";
import { DataTable } from "../components/DataTable";
import { EmptyState } from "../components/EmptyState";
import { FilterBar } from "../components/FilterBar";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { SearchInput } from "../components/SearchInput";
import { StatusBadge } from "../components/StatusBadge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Label, Select, TextArea } from "../components/ui/field";
import { api, ApiError, teamKey } from "../services/api";
import type { AgentSummary, AgentVersion, Page } from "../types/api";

const steps = ["Basics", "Endpoint", "Auth", "Session", "HITL", "Test", "Review"];

export function AgentsPage() {
  const { team } = useAuth();
  const [params] = useSearchParams();
  const qParam = params.get("q") ?? "";
  const [q, setQ] = useState(qParam);
  useEffect(() => setQ(qParam), [qParam]);
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "agents", q),
    enabled: Boolean(team),
    queryFn: () => api<Page<AgentSummary>>(`/api/v1/teams/${team?.team_id}/agents?q=${encodeURIComponent(q)}`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader
        title="Agents"
        subtitle="Registered HTTP endpoints for this team."
        action={<Link to="/agents/new"><Button>Register agent</Button></Link>}
      />
      <FilterBar>
        <SearchInput value={q} onChange={setQ} placeholder="Search agents" />
      </FilterBar>
      {query.isError ? <p className="text-sm text-danger">Agents could not be loaded.</p> : null}
      {!query.data?.items.length ? <EmptyState title="No agents" body="Register an HTTP agent to start evaluating it." /> : (
        <DataTable
          columns={["Name", "Version", "Capabilities", "Demo"]}
          empty="No agents"
          rows={query.data.items.map((agent) => [
            <Link key={agent.id} className="font-medium text-brand" to={`/agents/${agent.id}`}>{agent.name}</Link>,
            agent.latest_version?.version ?? "—",
            [agent.latest_version?.supports_single_turn ? "single" : null, agent.latest_version?.supports_multi_turn ? "multi" : null, agent.latest_version?.supports_hitl ? "HITL" : null].filter(Boolean).join(", "),
            agent.is_demo ? "Demo" : "Team",
          ])}
        />
      )}
    </div>
  );
}

export function AgentDetailPage() {
  const { id = "" } = useParams();
  const { team } = useAuth();
  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "agent", id),
    enabled: Boolean(team && id),
    queryFn: () => api<{ name: string; description: string; is_demo: boolean; versions: AgentVersion[]; evaluations: Array<{ id: string; name: string; status: string }> }>(`/api/v1/teams/${team?.team_id}/agents/${id}`),
  });
  if (query.isLoading) return <LoadingSkeleton />;
  if (!query.data) return <EmptyState title="Agent unavailable" body="This agent is not in the active team." />;
  const version = query.data.versions[0];
  return (
    <div>
      <PageHeader title={query.data.name} subtitle={query.data.description || "No description"} />
      {version ? (
        <Card className="grid gap-4 p-5 md:grid-cols-2">
          <p className="text-sm"><span className="text-muted">Endpoint</span><br />{version.endpoint_url}</p>
          <p className="text-sm"><span className="text-muted">Session</span><br />{version.session_strategy}</p>
          <p className="text-sm"><span className="text-muted">Auth</span><br />{version.auth_type} {version.secret_configured ? "(secret stored)" : ""}</p>
          <p className="text-sm"><span className="text-muted">Resume</span><br />{version.resume_endpoint_url || "—"}</p>
        </Card>
      ) : null}
      <h2 className="mb-3 mt-6 text-lg font-semibold">Versions</h2>
      <DataTable
        columns={["Version", "Status", "Validated"]}
        empty="No versions"
        rows={query.data.versions.map((item) => [item.version, <StatusBadge key={item.id} status={item.status} />, item.last_validated_at ? "Validated" : "Not validated"])}
      />
      <h2 className="mb-3 mt-6 text-lg font-semibold">Evaluation history</h2>
      <DataTable
        columns={["Run", "Status"]}
        empty="No evaluations yet."
        rows={query.data.evaluations.map((item) => [<Link key={item.id} to={`/evaluations/${item.id}`}>{item.name}</Link>, <StatusBadge key={`${item.id}-s`} status={item.status} />])}
      />
    </div>
  );
}

export function AgentWizardPage() {
  const { team } = useAuth();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [step, setStep] = useState(0);
  const [form, setForm] = useState({
    name: "",
    description: "",
    version: "1.0.0",
    endpoint_url: "http://localhost:8090/v1/qa",
    http_method: "POST",
    auth_type: "none",
    secret: "",
    timeout_seconds: 30,
    max_concurrency: 2,
    supports_single_turn: true,
    supports_multi_turn: false,
    supports_hitl: false,
    session_strategy: "none",
    resume_endpoint_url: "",
    sample_input: "What is the capital of France?",
  });
  const [validation, setValidation] = useState<string>("");
  const [versionId, setVersionId] = useState<string>("");
  const save = useMutation({
    mutationFn: () =>
      api<{ id: string; version: AgentVersion }>(`/api/v1/teams/${team?.team_id}/agents`, {
        method: "POST",
        body: JSON.stringify({
          ...form,
          secret: form.secret || null,
          resume_endpoint_url: form.resume_endpoint_url || null,
          request_mapping: { body_template: { message: "{{input}}", session_id: "{{session_id}}" } },
          response_mapping: { text_path: "answer", status_path: "status", session_id_path: "session_id" },
        }),
      }),
    onSuccess: async (body) => {
      setVersionId(body.version.id);
      toast.success("Agent saved");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "agents") });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Save failed"),
  });
  const set = (key: string, value: string | boolean | number) => setForm((current) => ({ ...current, [key]: value }));
  return (
    <div>
      <PageHeader title="Register agent" subtitle={`Step ${step + 1} of ${steps.length}: ${steps[step]}`} />
      <ol className="mb-6 flex flex-wrap gap-2">
        {steps.map((label, index) => (
          <li key={label} className={`rounded-full px-3 py-1 text-xs ${index === step ? "bg-brand text-white" : "bg-white text-muted"}`}>{label}</li>
        ))}
      </ol>
      <Card className="space-y-4 p-6">
        {step === 0 && (
          <>
            <div><Label>Name</Label><Input aria-label="Name" value={form.name} onChange={(event) => set("name", event.target.value)} /></div>
            <div><Label>Description</Label><TextArea value={form.description} onChange={(event) => set("description", event.target.value)} /></div>
            <div><Label>Version</Label><Input value={form.version} onChange={(event) => set("version", event.target.value)} /></div>
          </>
        )}
        {step === 1 && (
          <>
            <div><Label>Endpoint URL</Label><Input aria-label="Endpoint URL" value={form.endpoint_url} onChange={(event) => set("endpoint_url", event.target.value)} /></div>
            <div><Label>Method</Label><Select value={form.http_method} onChange={(event) => set("http_method", event.target.value)}><option>POST</option><option>PUT</option><option>GET</option></Select></div>
            <div><Label>Timeout seconds</Label><Input type="number" value={form.timeout_seconds} onChange={(event) => set("timeout_seconds", Number(event.target.value))} /></div>
          </>
        )}
        {step === 2 && (
          <>
            <div><Label>Authentication</Label><Select value={form.auth_type} onChange={(event) => set("auth_type", event.target.value)}><option value="none">None</option><option value="bearer">Bearer</option><option value="api_key">API key</option><option value="basic">Basic</option></Select></div>
            <div><Label>Secret</Label><Input type="password" value={form.secret} onChange={(event) => set("secret", event.target.value)} /></div>
          </>
        )}
        {step === 3 && (
          <>
            <div><Label>Session strategy</Label><Select value={form.session_strategy} onChange={(event) => set("session_strategy", event.target.value)}><option value="none">None</option><option value="server_managed">Server-managed</option><option value="client_managed">Client-managed</option><option value="history_managed">History-managed</option></Select></div>
            <label className="flex gap-2 text-sm"><input type="checkbox" checked={form.supports_single_turn} onChange={(event) => set("supports_single_turn", event.target.checked)} /> Single-turn</label>
            <label className="flex gap-2 text-sm"><input type="checkbox" checked={form.supports_multi_turn} onChange={(event) => set("supports_multi_turn", event.target.checked)} /> Multi-turn</label>
          </>
        )}
        {step === 4 && (
          <>
            <label className="flex gap-2 text-sm"><input type="checkbox" checked={form.supports_hitl} onChange={(event) => set("supports_hitl", event.target.checked)} /> HITL capable</label>
            <div><Label>Resume endpoint</Label><Input value={form.resume_endpoint_url} onChange={(event) => set("resume_endpoint_url", event.target.value)} /></div>
          </>
        )}
        {step === 5 && (
          <>
            <p className="text-sm text-muted">Save the agent, then confirm a live request. Nothing is called until you confirm.</p>
            <div><Label>Sample input</Label><Input value={form.sample_input} onChange={(event) => set("sample_input", event.target.value)} /></div>
            <Button type="button" variant="secondary" disabled={!versionId} onClick={async () => {
              try {
                const result = await api<Record<string, unknown>>(`/api/v1/teams/${team?.team_id}/agent-versions/${versionId}/validate`, {
                  method: "POST",
                  body: JSON.stringify({ confirm: true, sample_input: form.sample_input }),
                });
                setValidation(JSON.stringify(result, null, 2));
              } catch (error) {
                toast.error(error instanceof ApiError ? error.message : "Validation failed");
              }
            }}>Confirm and test connection</Button>
            {validation ? <pre className="overflow-auto rounded-xl bg-page p-3 text-xs">{validation}</pre> : null}
          </>
        )}
        {step === 6 && <p className="text-sm">Review {form.name} at {form.endpoint_url}. Secrets stay encrypted on the server.</p>}
        <div className="flex justify-between">
          <Button type="button" variant="secondary" disabled={step === 0} onClick={() => setStep((value) => value - 1)}>Back</Button>
          {step < 5 ? <Button type="button" onClick={() => setStep((value) => value + 1)}>Next</Button> : null}
          {step === 5 ? <Button type="button" onClick={() => save.mutate()} disabled={save.isPending}>{versionId ? "Saved" : "Save draft endpoint"}</Button> : null}
          {step === 6 ? <Button type="button" onClick={() => navigate("/agents")}>Finish</Button> : null}
        </div>
      </Card>
    </div>
  );
}
