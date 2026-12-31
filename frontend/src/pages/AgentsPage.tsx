import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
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

const steps = ["Basics", "Endpoint", "Auth", "Session", "HITL", "Langfuse", "Test", "Review"];

const DEFAULT_ONLINE_EVALUATORS = ["safety_latency_slo", "safety_unauthorized_tool", "step_budget"];

type AgentFormState = {
  name: string;
  description: string;
  version: string;
  endpoint_url: string;
  http_method: string;
  auth_type: string;
  secret: string;
  timeout_seconds: number;
  max_concurrency: number;
  supports_single_turn: boolean;
  supports_multi_turn: boolean;
  supports_hitl: boolean;
  session_strategy: string;
  resume_endpoint_url: string;
  request_mapping: Record<string, unknown>;
  response_mapping: Record<string, unknown>;
  sample_input: string;
  langfuse_enabled: boolean;
  langfuse_host: string;
  langfuse_public_key: string;
  langfuse_secret: string;
  langfuse_project_name: string;
  langfuse_trace_id_path: string;
  online_eval_enabled: boolean;
  online_sample_rate: number;
  online_evaluator_keys: string[];
};

const defaultForm = (): AgentFormState => ({
  name: "",
  description: "",
  version: "1.0.0",
  endpoint_url: "http://mock-agent:8090/v1/qa",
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
  request_mapping: { body_template: { message: "{{input}}", session_id: "{{session_id}}" } },
  response_mapping: { text_path: "answer", status_path: "status", session_id_path: "session_id" },
  sample_input: "What is the capital of France?",
  langfuse_enabled: false,
  langfuse_host: "",
  langfuse_public_key: "",
  langfuse_secret: "",
  langfuse_project_name: "",
  langfuse_trace_id_path: "trace_id",
  online_eval_enabled: false,
  online_sample_rate: 0.1,
  online_evaluator_keys: DEFAULT_ONLINE_EVALUATORS,
});

function bumpVersion(label: string): string {
  const parts = label.split(".").map((part) => Number(part));
  if (parts.length >= 3 && parts.every((n) => Number.isFinite(n))) {
    parts[2] += 1;
    return parts.join(".");
  }
  return `${label}-next`;
}

function formFromVersion(agentName: string, description: string, version: AgentVersion): AgentFormState {
  return {
    ...defaultForm(),
    name: agentName,
    description,
    version: bumpVersion(version.version),
    endpoint_url: version.endpoint_url,
    http_method: version.http_method,
    auth_type: version.auth_type,
    secret: "",
    timeout_seconds: version.timeout_seconds,
    max_concurrency: version.max_concurrency,
    supports_single_turn: version.supports_single_turn,
    supports_multi_turn: version.supports_multi_turn,
    supports_hitl: version.supports_hitl,
    session_strategy: version.session_strategy,
    resume_endpoint_url: version.resume_endpoint_url || "",
    request_mapping: version.request_mapping || defaultForm().request_mapping,
    response_mapping: version.response_mapping || defaultForm().response_mapping,
    langfuse_enabled: Boolean(version.langfuse?.enabled),
    langfuse_host: version.langfuse?.host || "",
    langfuse_public_key: "",
    langfuse_secret: "",
    langfuse_project_name: version.langfuse?.project_name || "",
    langfuse_trace_id_path: version.langfuse?.trace_id_path || "trace_id",
    online_eval_enabled: Boolean(version.online_eval?.enabled),
    online_sample_rate: version.online_eval?.sample_rate ?? 0.1,
    online_evaluator_keys: version.online_eval?.evaluator_keys?.length
      ? version.online_eval.evaluator_keys
      : DEFAULT_ONLINE_EVALUATORS,
  };
}

function payloadFromForm(form: AgentFormState) {
  return {
    name: form.name,
    description: form.description,
    version: form.version,
    endpoint_url: form.endpoint_url,
    http_method: form.http_method,
    auth_type: form.auth_type,
    secret: form.secret || null,
    timeout_seconds: form.timeout_seconds,
    max_concurrency: form.max_concurrency,
    supports_single_turn: form.supports_single_turn,
    supports_multi_turn: form.supports_multi_turn,
    supports_hitl: form.supports_hitl,
    session_strategy: form.session_strategy,
    resume_endpoint_url: form.resume_endpoint_url || null,
    request_mapping: form.request_mapping,
    response_mapping: form.response_mapping,
    langfuse: {
      enabled: form.langfuse_enabled,
      host: form.langfuse_host,
      public_key: form.langfuse_public_key,
      secret_key: form.langfuse_secret || null,
      project_name: form.langfuse_project_name,
      trace_id_path: form.langfuse_trace_id_path || null,
    },
    online_eval: {
      enabled: form.online_eval_enabled,
      sample_rate: form.online_sample_rate,
      evaluator_keys: form.online_evaluator_keys,
    },
  };
}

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
        subtitle="Register agents, then edit configuration anytime — each save publishes a new version."
        action={<Link to="/agents/new"><Button>Register agent</Button></Link>}
      />
      <FilterBar>
        <SearchInput value={q} onChange={setQ} placeholder="Search agents" />
      </FilterBar>
      {query.isError ? <p className="text-sm text-danger">Agents could not be loaded.</p> : null}
      {!query.data?.items.length ? <EmptyState title="No agents" body="Register an HTTP agent to start evaluating it." /> : (
        <DataTable
          columns={["Name", "Version", "Capabilities", "Actions"]}
          empty="No agents"
          rows={query.data.items.map((agent) => [
            <Link key={agent.id} className="font-medium text-brand" to={`/agents/${agent.id}`}>{agent.name}</Link>,
            agent.latest_version?.version ?? "—",
            [agent.latest_version?.supports_single_turn ? "single" : null, agent.latest_version?.supports_multi_turn ? "multi" : null, agent.latest_version?.supports_hitl ? "HITL" : null].filter(Boolean).join(", "),
            <div key={`${agent.id}-actions`} className="flex flex-wrap gap-3 text-sm">
              <Link className="font-medium text-brand" to={`/agents/${agent.id}/edit`}>Edit</Link>
              <Link className="text-muted" to={`/agents/${agent.id}`}>Details</Link>
            </div>,
          ])}
        />
      )}
    </div>
  );
}

export function AgentDetailPage() {
  const { id = "" } = useParams();
  const { team } = useAuth();
  const client = useQueryClient();
  const [desc, setDesc] = useState("");
  const [metaDirty, setMetaDirty] = useState(false);

  const query = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "agent", id),
    enabled: Boolean(team && id),
    queryFn: () => api<{ name: string; description: string; is_demo: boolean; versions: AgentVersion[]; evaluations: Array<{ id: string; name: string; status: string }> }>(`/api/v1/teams/${team?.team_id}/agents/${id}`),
  });

  useEffect(() => {
    if (query.data && !metaDirty) setDesc(query.data.description || "");
  }, [query.data, metaDirty]);

  const saveMeta = useMutation({
    mutationFn: () =>
      api(`/api/v1/teams/${team?.team_id}/agents/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ description: desc }),
      }),
    onSuccess: async () => {
      toast.success("Agent details saved");
      setMetaDirty(false);
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "agent", id) });
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "agents") });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save"),
  });

  if (query.isLoading) return <LoadingSkeleton />;
  if (!query.data) return <EmptyState title="Agent unavailable" body="This agent is not in the active team." />;
  const version = query.data.versions[0];
  return (
    <div>
      <PageHeader
        title={query.data.name}
        subtitle="View configuration or edit to publish a new version."
        action={
          <div className="flex flex-wrap gap-2">
            <Link to={`/agents/${id}/edit`}><Button>Edit configuration</Button></Link>
            <Link to="/agents"><Button variant="secondary">Back</Button></Link>
          </div>
        }
      />
      <Card className="mb-4 space-y-3 p-5">
        <div>
          <Label>Description</Label>
          <TextArea
            value={desc}
            disabled={query.data.is_demo}
            onChange={(event) => {
              setDesc(event.target.value);
              setMetaDirty(true);
            }}
          />
        </div>
        {!query.data.is_demo ? (
          <Button type="button" variant="secondary" disabled={!metaDirty || saveMeta.isPending} onClick={() => saveMeta.mutate()}>
            Save details
          </Button>
        ) : null}
      </Card>
      <p className="mb-4 text-sm text-muted">
        Endpoint, auth, and Langfuse settings are versioned. Use <strong>Edit configuration</strong> to change them — that publishes a new immutable version.
      </p>
      {version ? (
        <Card className="grid gap-4 p-5 md:grid-cols-2">
          <p className="text-sm"><span className="text-muted">Latest version</span><br />{version.version}</p>
          <p className="text-sm"><span className="text-muted">Endpoint</span><br />{version.endpoint_url}</p>
          <p className="text-sm"><span className="text-muted">Method / timeout</span><br />{version.http_method} · {version.timeout_seconds}s · concurrency {version.max_concurrency}</p>
          <p className="text-sm"><span className="text-muted">Session</span><br />{version.session_strategy}</p>
          <p className="text-sm"><span className="text-muted">Auth</span><br />{version.auth_type} {version.secret_configured ? "(secret stored)" : ""}</p>
          <p className="text-sm"><span className="text-muted">Resume</span><br />{version.resume_endpoint_url || "—"}</p>
          <p className="text-sm">
            <span className="text-muted">Langfuse pull</span><br />
            {version.langfuse?.enabled ? `Enabled · ${version.langfuse.host || "host set"}` : "Off"}
            {version.langfuse?.configured ? " · configured" : ""}
          </p>
          <p className="text-sm">
            <span className="text-muted">Online evaluation</span><br />
            {version.online_eval?.enabled
              ? `On · sample ${version.online_eval.sample_rate}`
              : "Off"}
          </p>
        </Card>
      ) : null}
      <h2 className="mb-3 mt-6 text-lg font-semibold">Versions</h2>
      <DataTable
        columns={["Version", "Status", "Validated", "Actions"]}
        empty="No versions"
        rows={query.data.versions.map((item) => [
          item.version,
          <StatusBadge key={item.id} status={item.status} />,
          item.last_validated_at ? "Validated" : "Not validated",
          <Link key={`${item.id}-edit`} className="text-sm font-medium text-brand" to={`/agents/${id}/edit?fromVersion=${item.id}`}>
            Edit from this
          </Link>,
        ])}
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

function AgentWizard({ mode, agentId }: { mode: "create" | "edit"; agentId?: string }) {
  const { team } = useAuth();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [params] = useSearchParams();
  const fromVersion = params.get("fromVersion");
  const [step, setStep] = useState(0);
  const [form, setForm] = useState<AgentFormState>(defaultForm);
  const [validation, setValidation] = useState("");
  const [versionId, setVersionId] = useState("");
  const [hydrated, setHydrated] = useState(mode === "create");
  const [showMappings, setShowMappings] = useState(false);
  const [mappingError, setMappingError] = useState("");

  const existing = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "agent", agentId),
    enabled: Boolean(team && mode === "edit" && agentId),
    queryFn: () =>
      api<{ name: string; description: string; versions: AgentVersion[] }>(`/api/v1/teams/${team?.team_id}/agents/${agentId}`),
  });

  useEffect(() => {
    if (mode !== "edit" || !existing.data?.versions?.length || hydrated) return;
    const source =
      (fromVersion ? existing.data.versions.find((item) => item.id === fromVersion) : null) ??
      existing.data.versions[0];
    setForm(formFromVersion(existing.data.name, existing.data.description, source));
    setHydrated(true);
  }, [existing.data, fromVersion, hydrated, mode]);

  const save = useMutation({
    mutationFn: async () => {
      const body = payloadFromForm(form);
      if (mode === "edit" && agentId) {
        const version = await api<AgentVersion>(`/api/v1/teams/${team?.team_id}/agents/${agentId}/versions`, {
          method: "POST",
          body: JSON.stringify(body),
        });
        return { id: agentId, version };
      }
      return api<{ id: string; version: AgentVersion }>(`/api/v1/teams/${team?.team_id}/agents`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: async (body) => {
      setVersionId(body.version.id);
      toast.success(mode === "edit" ? `Saved as version ${body.version.version}` : "Agent saved");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "agents") });
      if (agentId) {
        await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "agent", agentId) });
      }
      setStep(7);
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Save failed"),
  });

  const set = <K extends keyof AgentFormState>(key: K, value: AgentFormState[K]) =>
    setForm((current) => ({ ...current, [key]: value }));

  if (mode === "edit" && (existing.isLoading || !hydrated)) return <LoadingSkeleton />;
  if (mode === "edit" && existing.isError) {
    return <EmptyState title="Agent unavailable" body="Cannot load this agent for editing." />;
  }

  const cancelTo = agentId ? `/agents/${agentId}` : "/agents";

  return (
    <div>
      <PageHeader
        title={mode === "edit" ? `Edit ${form.name || "agent"}` : "Register agent"}
        subtitle={
          mode === "edit"
            ? `Publishing as version ${form.version} · Step ${step + 1}: ${steps[step]}`
            : `Step ${step + 1} of ${steps.length}: ${steps[step]}`
        }
        action={
          <Button type="button" variant="secondary" onClick={() => navigate(cancelTo)}>
            Cancel
          </Button>
        }
      />
      <ol className="mb-6 flex flex-wrap gap-2">
        {steps.map((label, index) => (
          <li key={label}>
            <button
              type="button"
              className={`rounded-full px-3 py-1 text-xs ${index === step ? "bg-brand text-white" : "bg-white text-muted hover:text-ink"}`}
              onClick={() => setStep(index)}
            >
              {label}
            </button>
          </li>
        ))}
      </ol>
      <Card className="space-y-4 p-6">
        {step === 0 && (
          <>
            <div><Label>Name</Label><Input aria-label="Name" value={form.name} onChange={(event) => set("name", event.target.value)} disabled={mode === "edit"} /></div>
            <div>
              <Label>Description</Label>
              <TextArea value={form.description} onChange={(event) => set("description", event.target.value)} />
              {mode === "edit" ? <p className="mt-1 text-xs text-muted">Saved with the new version and on the agent record.</p> : null}
            </div>
            <div>
              <Label>Version label</Label>
              <Input value={form.version} onChange={(event) => set("version", event.target.value)} />
              {mode === "edit" ? <p className="mt-1 text-xs text-muted">Must be unique. Suggested bump is pre-filled.</p> : null}
            </div>
          </>
        )}
        {step === 1 && (
          <>
            <div>
              <Label>Endpoint URL</Label>
              <Input aria-label="Endpoint URL" value={form.endpoint_url} onChange={(event) => set("endpoint_url", event.target.value)} />
              <p className="mt-1 text-xs text-muted">
                Docker mock: <code className="rounded bg-soft px-1">http://mock-agent:8090/v1/qa</code>.
                Do not use <code className="rounded bg-soft px-1">localhost</code> from Compose.
              </p>
            </div>
            <div className="grid gap-3 md:grid-cols-3">
              <div><Label>Method</Label><Select value={form.http_method} onChange={(event) => set("http_method", event.target.value)}><option>POST</option><option>PUT</option><option>GET</option></Select></div>
              <div><Label>Timeout seconds</Label><Input type="number" value={form.timeout_seconds} onChange={(event) => set("timeout_seconds", Number(event.target.value))} /></div>
              <div><Label>Max concurrency</Label><Input type="number" value={form.max_concurrency} onChange={(event) => set("max_concurrency", Number(event.target.value))} /></div>
            </div>
            <button type="button" className="text-sm font-medium text-brand" onClick={() => setShowMappings((value) => !value)}>
              {showMappings ? "Hide" : "Show"} request / response mapping
            </button>
            {showMappings ? (
              <div className="grid gap-3 md:grid-cols-2">
                <div>
                  <Label>Request mapping (JSON)</Label>
                  <TextArea
                    className="min-h-32 font-mono text-xs"
                    value={JSON.stringify(form.request_mapping, null, 2)}
                    onChange={(event) => {
                      try {
                        set("request_mapping", JSON.parse(event.target.value) as Record<string, unknown>);
                        setMappingError("");
                      } catch {
                        setMappingError("Invalid request mapping JSON");
                      }
                    }}
                  />
                </div>
                <div>
                  <Label>Response mapping (JSON)</Label>
                  <TextArea
                    className="min-h-32 font-mono text-xs"
                    value={JSON.stringify(form.response_mapping, null, 2)}
                    onChange={(event) => {
                      try {
                        set("response_mapping", JSON.parse(event.target.value) as Record<string, unknown>);
                        setMappingError("");
                      } catch {
                        setMappingError("Invalid response mapping JSON");
                      }
                    }}
                  />
                </div>
                {mappingError ? <p className="text-sm text-danger md:col-span-2">{mappingError}</p> : null}
              </div>
            ) : null}
          </>
        )}
        {step === 2 && (
          <>
            <div><Label>Authentication</Label><Select value={form.auth_type} onChange={(event) => set("auth_type", event.target.value)}><option value="none">None</option><option value="bearer">Bearer</option><option value="api_key">API key</option><option value="basic">Basic</option></Select></div>
            <div>
              <Label>Secret</Label>
              <Input type="password" value={form.secret} onChange={(event) => set("secret", event.target.value)} placeholder={mode === "edit" ? "Leave blank to keep previous secret" : ""} />
              {mode === "edit" ? <p className="mt-1 text-xs text-muted">Previous secrets are not shown. Leave blank to reuse the last version&apos;s secret.</p> : null}
            </div>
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
            <p className="text-sm text-muted">Optional. Evalastra pulls trajectories from this agent&apos;s Langfuse project (not team export).</p>
            <label className="flex gap-2 text-sm"><input type="checkbox" checked={form.langfuse_enabled} onChange={(event) => set("langfuse_enabled", event.target.checked)} /> Enable Langfuse trace pull</label>
            <div><Label>Langfuse host</Label><Input value={form.langfuse_host} onChange={(event) => set("langfuse_host", event.target.value)} placeholder="https://cloud.langfuse.com" /></div>
            <div><Label>Public key</Label><Input value={form.langfuse_public_key} onChange={(event) => set("langfuse_public_key", event.target.value)} placeholder={mode === "edit" ? "Leave blank to keep previous" : ""} /></div>
            <div><Label>Secret key</Label><Input type="password" value={form.langfuse_secret} onChange={(event) => set("langfuse_secret", event.target.value)} placeholder={mode === "edit" ? "Leave blank to keep previous" : ""} /></div>
            <div><Label>Project name</Label><Input value={form.langfuse_project_name} onChange={(event) => set("langfuse_project_name", event.target.value)} /></div>
            <div><Label>Trace id JSON path</Label><Input value={form.langfuse_trace_id_path} onChange={(event) => set("langfuse_trace_id_path", event.target.value)} /></div>
            <label className="flex gap-2 text-sm"><input type="checkbox" checked={form.online_eval_enabled} onChange={(event) => set("online_eval_enabled", event.target.checked)} /> Enable online evaluation sampling</label>
            <div><Label>Sample rate (0–1)</Label><Input type="number" step="0.01" min={0} max={1} value={form.online_sample_rate} onChange={(event) => set("online_sample_rate", Number(event.target.value))} /></div>
          </>
        )}
        {step === 6 && (
          <>
            <p className="text-sm text-muted">
              {mode === "edit" ? "Save your changes as a new version, then optionally test the endpoint." : "Save the agent, then confirm a live request."}
              {" "}Nothing is called until you confirm.
            </p>
            <div><Label>Sample input</Label><Input value={form.sample_input} onChange={(event) => set("sample_input", event.target.value)} /></div>
            <div className="flex flex-wrap gap-2">
              <Button type="button" onClick={() => save.mutate()} disabled={save.isPending || Boolean(mappingError)}>
                {versionId ? "Saved" : mode === "edit" ? "Save changes" : "Save agent"}
              </Button>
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
              }}>Test connection</Button>
            </div>
            {validation ? <pre className="overflow-auto rounded-xl bg-page p-3 text-xs">{validation}</pre> : null}
          </>
        )}
        {step === 7 && (
          <div className="space-y-2 text-sm">
            <p>{form.name} @ {form.version} → {form.endpoint_url}</p>
            <p>Langfuse pull: {form.langfuse_enabled ? "enabled" : "off"} · Online eval: {form.online_eval_enabled ? "enabled" : "off"}</p>
            <p className="text-muted">Use this version when launching evaluations.</p>
          </div>
        )}
        <div className="flex justify-between">
          <Button type="button" variant="secondary" disabled={step === 0} onClick={() => setStep((value) => value - 1)}>Back</Button>
          <div className="flex gap-2">
            {step < 6 ? <Button type="button" onClick={() => setStep((value) => value + 1)}>Next</Button> : null}
            {step === 6 && versionId ? <Button type="button" onClick={() => setStep(7)}>Review</Button> : null}
            {step === 7 ? (
              <Button type="button" onClick={() => navigate(agentId ? `/agents/${agentId}` : "/agents")}>Done</Button>
            ) : null}
          </div>
        </div>
      </Card>
    </div>
  );
}

export function AgentWizardPage() {
  return <AgentWizard mode="create" />;
}

export function AgentEditPage() {
  const { id = "" } = useParams();
  return <AgentWizard mode="edit" agentId={id} />;
}
