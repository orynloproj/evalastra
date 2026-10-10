import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { useAuth } from "../app/auth";
import { ConversationViewer } from "../components/ConversationViewer";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { StatusBadge } from "../components/StatusBadge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Label, Select, TextArea } from "../components/ui/field";
import { api, ApiError, teamKey } from "../services/api";
import type { Page, SuiteSummary } from "../types/api";

export function SuitesPage() {
  const { team } = useAuth();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [selected, setSelected] = useState<string>("");
  const [content, setContent] = useState('[{"name":"Capital","case_type":"single_turn","input":"What is the capital of France?","expected":"Paris"}]');
  const [format, setFormat] = useState("json");
  const [caseType, setCaseType] = useState("single_turn");
  const [turns, setTurns] = useState([{ user_message: "My name is Ada", expected_response: "Thanks, I noted that." }, { user_message: "What is my name?", expected_response: "Your name is Ada" }]);
  const suites = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "suites"),
    enabled: Boolean(team),
    queryFn: () => api<Page<SuiteSummary>>(`/api/v1/teams/${team?.team_id}/suites`),
  });
  const active = suites.data?.items.find((item) => item.id === selected) ?? suites.data?.items[0];
  const cases = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "cases", active?.dataset_version_id),
    enabled: Boolean(team && active?.dataset_version_id),
    queryFn: async () => {
      const datasets = await api<Page<{ id: string; latest_version: { id: string } | null }>>(`/api/v1/teams/${team?.team_id}/datasets`);
      const dataset = datasets.items.find((item) => item.latest_version?.id === active?.dataset_version_id);
      if (!dataset) return { items: [], total: 0 };
      return api<{ items: Array<{ id: string; name: string; case_type: string; turns: Array<{ user_message: string; expected_response: string }> }>; total: number }>(`/api/v1/teams/${team?.team_id}/datasets/${dataset.id}/cases`);
    },
  });
  const create = useMutation({
    mutationFn: () => api<{ id: string }>(`/api/v1/teams/${team?.team_id}/suites`, { method: "POST", body: JSON.stringify({ name, description: "Created in Evalastra" }) }),
    onSuccess: async (body) => {
      toast.success("Suite created");
      setSelected(body.id);
      setName("");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not create suite"),
  });
  if (suites.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader title="Test suites" subtitle="Draft, upload, and publish immutable dataset versions." />
      <Card className="mb-6 flex flex-wrap gap-3 p-4">
        <Input placeholder="Suite name" value={name} onChange={(event) => setName(event.target.value)} />
        <Button onClick={() => create.mutate()} disabled={!name || create.isPending}>Create suite</Button>
      </Card>
      {!suites.data?.items.length ? <EmptyState title="No suites" body="Create a suite to add single-turn, multi-turn, or HITL cases." /> : (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <div className="space-y-3">
            {suites.data.items.map((suite) => (
              <button key={suite.id} className="w-full rounded-2xl border border-line bg-white p-4 text-left" onClick={() => setSelected(suite.id)}>
                <p className="font-medium">{suite.name}</p>
                <p className="text-xs text-muted">{suite.is_demo ? "Demo data" : "Team data"}</p>
                <StatusBadge status={suite.status} />
              </button>
            ))}
          </div>
          <Card className="space-y-4 p-5">
            <h2 className="text-lg font-semibold">{active?.name}</h2>
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <Label>Upload format</Label>
                <Select value={format} onChange={(event) => setFormat(event.target.value)}>
                  <option value="json">JSON</option>
                  <option value="jsonl">JSONL</option>
                  <option value="csv">CSV</option>
                </Select>
              </div>
              <div>
                <Label>Editor</Label>
                <Select value={caseType} onChange={(event) => setCaseType(event.target.value)}>
                  <option value="single_turn">Single-turn</option>
                  <option value="multi_turn">Multi-turn</option>
                  <option value="hitl">HITL</option>
                </Select>
              </div>
            </div>
            {caseType === "multi_turn" ? <ConversationViewer turns={turns.map((turn, index) => ({ turn_index: index, ...turn }))} /> : null}
            {caseType === "hitl" ? (
              <ol className="grid gap-2 text-sm md:grid-cols-4">
                {["Pause", "Decision", "Resume", "Outcome"].map((item) => (
                  <li key={item} className="rounded-xl bg-soft px-3 py-4 text-center font-medium text-brand">{item}</li>
                ))}
              </ol>
            ) : null}
            <TextArea aria-label="Case content" value={content} onChange={(event) => setContent(event.target.value)} />
            <div className="flex gap-2">
              <Button variant="secondary" onClick={async () => {
                const preview = await api<{ count: number }>(`/api/v1/teams/${team?.team_id}/dataset-versions/${active?.dataset_version_id}/import`, {
                  method: "POST",
                  body: JSON.stringify({ format, content, dry_run: true }),
                });
                toast.success(`Preview accepted ${preview.count} cases`);
              }}>Preview</Button>
              <Button onClick={async () => {
                try {
                  if (caseType === "multi_turn" && active?.dataset_version_id) {
                    await api(`/api/v1/teams/${team?.team_id}/dataset-versions/${active.dataset_version_id}/cases`, {
                      method: "POST",
                      body: JSON.stringify([{ name: "Conversation", case_type: "multi_turn", turns: turns.map((turn, index) => ({ turn_index: index, turn_key: `t${index}`, ...turn })) }]),
                    });
                  } else {
                    await api(`/api/v1/teams/${team?.team_id}/dataset-versions/${active?.dataset_version_id}/import`, {
                      method: "POST",
                      body: JSON.stringify({ format, content, dry_run: false }),
                    });
                  }
                  toast.success("Cases saved");
                  setTurns(turns);
                  await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "cases") });
                } catch (error) {
                  toast.error(error instanceof ApiError ? error.message : "Upload failed");
                }
              }}>Save cases</Button>
              <Button variant="secondary" onClick={async () => {
                try {
                  await api(`/api/v1/teams/${team?.team_id}/dataset-versions/${active?.dataset_version_id}/publish`, { method: "POST" });
                  toast.success("Published");
                  await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
                } catch (error) {
                  toast.error(error instanceof ApiError ? error.message : "Publish failed");
                }
              }}>Publish</Button>
              <Button variant="ghost" onClick={async () => {
                if (!active) return;
                await api(`/api/v1/teams/${team?.team_id}/suites/${active.id}/duplicate`, { method: "POST" });
                toast.success("Suite duplicated");
                await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
              }}>Duplicate</Button>
            </div>
            <p className="text-sm text-muted">{cases.data?.total ?? 0} cases in the latest version.</p>
          </Card>
        </div>
      )}
    </div>
  );
}
