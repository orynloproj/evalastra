import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../app/auth";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PageHeader } from "../components/layout/AppShell";
import { StatusBadge } from "../components/StatusBadge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Label, Select, TextArea } from "../components/ui/field";
import { api, ApiError, teamKey } from "../services/api";
import type { Page, SuiteSummary } from "../types/api";

type InputMode = "interactive" | "json";

type TurnDraft = {
  user_message: string;
  expected_response: string;
};

type CaseDraft = {
  name: string;
  case_type: "single_turn" | "multi_turn" | "hitl";
  input: string;
  expected: string;
  tags: string;
  turns: TurnDraft[];
};

type ApiCase = {
  id: string;
  name: string;
  case_type: string;
  input_text?: string;
  expected_output?: string;
  tags?: string[] | string;
  turns: Array<{ user_message: string; expected_response: string }>;
};

const SAMPLE_CASES: CaseDraft[] = [
  {
    name: "Capital",
    case_type: "single_turn",
    input: "What is the capital of France?",
    expected: "Paris",
    tags: "",
    turns: [],
  },
];

function emptyCase(caseType: CaseDraft["case_type"] = "single_turn"): CaseDraft {
  return {
    name: "",
    case_type: caseType,
    input: "",
    expected: "",
    tags: "",
    turns:
      caseType === "multi_turn"
        ? [
            { user_message: "", expected_response: "" },
            { user_message: "", expected_response: "" },
          ]
        : [],
  };
}

function casesToJson(cases: CaseDraft[]): string {
  return JSON.stringify(
    cases.map((item) => {
      const tags = item.tags
        .split(",")
        .map((tag) => tag.trim())
        .filter(Boolean);
      const base: Record<string, unknown> = {
        name: item.name || "case",
        case_type: item.case_type,
      };
      if (tags.length) base.tags = tags;
      if (item.case_type === "multi_turn") {
        base.turns = item.turns.map((turn, index) => ({
          turn_index: index,
          turn_key: `t${index}`,
          user_message: turn.user_message,
          expected_response: turn.expected_response,
        }));
      } else {
        base.input = item.input;
        base.expected = item.expected;
      }
      return base;
    }),
    null,
    2,
  );
}

function jsonToCases(raw: string): CaseDraft[] {
  const parsed = JSON.parse(raw) as unknown;
  const list = Array.isArray(parsed) ? parsed : (parsed as { cases?: unknown[] })?.cases;
  if (!Array.isArray(list) || !list.length) {
    throw new Error("JSON must be a non-empty array of cases");
  }
  return list.map((item) => {
    const row = (item ?? {}) as Record<string, unknown>;
    const caseType = String(row.case_type || row.type || "single_turn") as CaseDraft["case_type"];
    const turnsRaw = Array.isArray(row.turns) ? row.turns : [];
    return {
      name: String(row.name || "case"),
      case_type: caseType === "multi_turn" || caseType === "hitl" ? caseType : "single_turn",
      input: String(row.input ?? row.input_text ?? ""),
      expected: String(row.expected ?? row.expected_output ?? ""),
      tags: Array.isArray(row.tags) ? row.tags.map(String).join(", ") : String(row.tags || ""),
      turns: turnsRaw.map((turn) => {
        const t = (turn ?? {}) as Record<string, unknown>;
        return {
          user_message: String(t.user_message || ""),
          expected_response: String(t.expected_response || ""),
        };
      }),
    };
  });
}

function apiCasesToDraft(items: ApiCase[]): CaseDraft[] {
  if (!items.length) return [emptyCase()];
  return items.map((row) => {
    const caseType = (row.case_type === "multi_turn" || row.case_type === "hitl" ? row.case_type : "single_turn") as CaseDraft["case_type"];
    return {
      name: row.name || "case",
      case_type: caseType,
      input: row.input_text || "",
      expected: row.expected_output || "",
      tags: Array.isArray(row.tags) ? row.tags.join(", ") : String(row.tags || ""),
      turns: (row.turns || []).map((turn) => ({
        user_message: turn.user_message || "",
        expected_response: turn.expected_response || "",
      })),
    };
  });
}

export function SuitesPage() {
  const { team } = useAuth();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const suiteParam = params.get("suite") ?? "";
  const [name, setName] = useState("");
  const [selected, setSelected] = useState<string>(suiteParam);
  const [suiteName, setSuiteName] = useState("");
  const [suiteDesc, setSuiteDesc] = useState("");
  const [metaDirty, setMetaDirty] = useState(false);
  const [inputMode, setInputMode] = useState<InputMode>("interactive");
  const [casesDraft, setCasesDraft] = useState<CaseDraft[]>(SAMPLE_CASES);
  const [content, setContent] = useState(() => casesToJson(SAMPLE_CASES));
  const [format, setFormat] = useState("json");
  const [editorDirty, setEditorDirty] = useState(false);
  const hydratedKey = useRef<string>("");

  useEffect(() => {
    if (suiteParam) setSelected(suiteParam);
  }, [suiteParam]);

  const suites = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "suites"),
    enabled: Boolean(team),
    queryFn: () => api<Page<SuiteSummary>>(`/api/v1/teams/${team?.team_id}/suites`),
  });
  const active =
    suites.data?.items.find((item) => item.id === selected) ??
    suites.data?.items.find((item) => item.id === suiteParam) ??
    suites.data?.items.find((item) => item.status === "draft") ??
    suites.data?.items[0];
  const isPublished = active?.status === "published";

  useEffect(() => {
    if (!active) return;
    if (!metaDirty) {
      setSuiteName(active.name);
      setSuiteDesc(active.description || "");
    }
    if (active.id !== suiteParam) {
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set("suite", active.id);
        return next;
      }, { replace: true });
    }
  }, [active, metaDirty, setParams, suiteParam]);
  const cases = useQuery({
    queryKey: teamKey(team?.team_id ?? null, "cases", active?.dataset_version_id),
    enabled: Boolean(team && active?.dataset_version_id),
    queryFn: async () => {
      const datasets = await api<Page<{ id: string; latest_version: { id: string } | null }>>(`/api/v1/teams/${team?.team_id}/datasets`);
      const dataset = datasets.items.find((item) => item.latest_version?.id === active?.dataset_version_id);
      if (!dataset) return { items: [] as ApiCase[], total: 0 };
      return api<{ items: ApiCase[]; total: number }>(`/api/v1/teams/${team?.team_id}/datasets/${dataset.id}/cases?limit=200`);
    },
  });

  useEffect(() => {
    if (!active?.dataset_version_id || !cases.data) return;
    const key = `${active.id}:${active.dataset_version_id}:${cases.data.total}`;
    if (hydratedKey.current === key) return;
    if (editorDirty && hydratedKey.current.startsWith(`${active.id}:`)) return;
    const draft = apiCasesToDraft(cases.data.items);
    setCasesDraft(draft);
    setContent(casesToJson(draft));
    setInputMode("interactive");
    setEditorDirty(false);
    hydratedKey.current = key;
  }, [active?.id, active?.dataset_version_id, cases.data, editorDirty]);

  const create = useMutation({
    mutationFn: () =>
      api<{ id: string }>(`/api/v1/teams/${team?.team_id}/suites`, {
        method: "POST",
        body: JSON.stringify({ name, description: "Created in Evalastra" }),
      }),
    onSuccess: async (body) => {
      toast.success("Draft suite created — edit cases below, then publish");
      setSelected(body.id);
      setParams({ suite: body.id }, { replace: true });
      setName("");
      setMetaDirty(false);
      setCasesDraft([emptyCase()]);
      setContent(casesToJson([emptyCase()]));
      setEditorDirty(false);
      hydratedKey.current = "";
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not create suite"),
  });

  const saveMeta = useMutation({
    mutationFn: () =>
      api(`/api/v1/teams/${team?.team_id}/suites/${active?.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: suiteName, description: suiteDesc }),
      }),
    onSuccess: async () => {
      toast.success("Suite details saved");
      setMetaDirty(false);
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save suite details"),
  });

  function markDirty() {
    setEditorDirty(true);
  }

  function resolvedContent(): string {
    if (inputMode === "interactive") return casesToJson(casesDraft);
    return content;
  }

  function switchMode(next: InputMode) {
    if (next === inputMode) return;
    if (next === "json") {
      setContent(casesToJson(casesDraft));
      setFormat("json");
      setInputMode("json");
      return;
    }
    try {
      setCasesDraft(jsonToCases(content));
      setFormat("json");
      setInputMode("interactive");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Fix JSON before switching to interactive");
    }
  }

  function updateCase(index: number, patch: Partial<CaseDraft>) {
    markDirty();
    setCasesDraft((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  }

  function updateTurn(caseIndex: number, turnIndex: number, patch: Partial<TurnDraft>) {
    markDirty();
    setCasesDraft((prev) =>
      prev.map((item, i) => {
        if (i !== caseIndex) return item;
        return {
          ...item,
          turns: item.turns.map((turn, ti) => (ti === turnIndex ? { ...turn, ...patch } : turn)),
        };
      }),
    );
  }

  async function previewCases() {
    if (!active?.dataset_version_id) return;
    if (isPublished) {
      toast.error("Published suites are immutable. Duplicate to create an editable draft.");
      return;
    }
    try {
      const preview = await api<{ count: number }>(`/api/v1/teams/${team?.team_id}/dataset-versions/${active.dataset_version_id}/import`, {
        method: "POST",
        body: JSON.stringify({
          format: inputMode === "interactive" ? "json" : format,
          content: resolvedContent(),
          dry_run: true,
        }),
      });
      toast.success(`Preview accepted ${preview.count} cases`);
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "Preview failed");
    }
  }

  async function saveCases() {
    if (!active?.dataset_version_id) return;
    if (isPublished) {
      toast.error("Published suites are immutable. Duplicate to create an editable draft.");
      return;
    }
    try {
      await api(`/api/v1/teams/${team?.team_id}/dataset-versions/${active.dataset_version_id}/import`, {
        method: "POST",
        body: JSON.stringify({
          format: inputMode === "interactive" ? "json" : format,
          content: resolvedContent(),
          dry_run: false,
        }),
      });
      toast.success("Cases saved");
      setEditorDirty(false);
      hydratedKey.current = "";
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "cases") });
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "Upload failed");
    }
  }

  async function publishSuite() {
    if (!active?.dataset_version_id) return;
    if (isPublished) {
      toast.error("This suite is already published");
      return;
    }
    try {
      await api(`/api/v1/teams/${team?.team_id}/dataset-versions/${active.dataset_version_id}/publish`, { method: "POST" });
      toast.success("Published — suite is now immutable");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "Publish failed");
    }
  }

  async function duplicateSuite() {
    if (!active) return;
    try {
      const body = await api<{ id: string }>(`/api/v1/teams/${team?.team_id}/suites/${active.id}/duplicate`, { method: "POST" });
      setSelected(body.id);
      setParams({ suite: body.id }, { replace: true });
      setMetaDirty(false);
      setEditorDirty(false);
      hydratedKey.current = "";
      toast.success("Editable draft created — rename and edit cases below");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "cases") });
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "Duplicate failed");
    }
  }

  function selectSuite(suiteId: string) {
    if (editorDirty && !window.confirm("Discard unsaved case edits?")) return;
    setSelected(suiteId);
    setParams({ suite: suiteId }, { replace: true });
    setMetaDirty(false);
    setEditorDirty(false);
    hydratedKey.current = "";
  }

  async function deleteSuite() {
    if (!active) return;
    if (active.is_demo) {
      toast.error("Demo suites cannot be deleted");
      return;
    }
    if (!window.confirm(`Delete suite “${active.name}”? This cannot be undone.`)) return;
    try {
      await api(`/api/v1/teams/${team?.team_id}/suites/${active.id}`, { method: "DELETE" });
      setSelected("");
      hydratedKey.current = "";
      toast.success("Suite deleted");
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "suites") });
      await client.invalidateQueries({ queryKey: teamKey(team?.team_id ?? null, "cases") });
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "Delete failed");
    }
  }

  if (suites.isLoading) return <LoadingSkeleton />;
  return (
    <div>
      <PageHeader
        title="Test suites"
        subtitle="Select a suite to edit. Drafts are editable; published suites need an editable draft copy."
      />
      <Card className="mb-6 flex flex-wrap gap-3 p-4">
        <Input placeholder="New suite name" value={name} onChange={(event) => setName(event.target.value)} />
        <Button onClick={() => create.mutate()} disabled={!name || create.isPending}>
          Create draft suite
        </Button>
      </Card>
      {!suites.data?.items.length ? (
        <EmptyState title="No suites" body="Create a suite to add single-turn, multi-turn, or HITL cases." />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <div className="space-y-3">
            {suites.data.items.map((suite) => (
              <button
                key={suite.id}
                className={`w-full rounded-2xl border p-4 text-left ${
                  active?.id === suite.id ? "border-brand bg-soft" : "border-line bg-white"
                }`}
                onClick={() => selectSuite(suite.id)}
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="font-medium">{suite.name}</p>
                  {active?.id === suite.id ? (
                    <span className="shrink-0 text-[11px] font-medium text-brand">
                      {suite.status === "draft" ? "Editing" : "Viewing"}
                    </span>
                  ) : null}
                </div>
                <p className="text-xs text-muted">
                  {suite.is_demo ? "Demo" : "Team"} · {suite.status === "draft" ? "Editable draft" : "Published"}
                </p>
                <StatusBadge status={suite.status} />
              </button>
            ))}
          </div>
          <Card className="space-y-4 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1 space-y-3">
                <div>
                  <Label>Suite name</Label>
                  <Input
                    value={suiteName}
                    disabled={Boolean(active?.is_demo) || isPublished}
                    onChange={(event) => {
                      setSuiteName(event.target.value);
                      setMetaDirty(true);
                    }}
                  />
                </div>
                <div>
                  <Label>Description</Label>
                  <TextArea
                    value={suiteDesc}
                    disabled={Boolean(active?.is_demo) || isPublished}
                    onChange={(event) => {
                      setSuiteDesc(event.target.value);
                      setMetaDirty(true);
                    }}
                  />
                </div>
                {!isPublished && !active?.is_demo ? (
                  <Button type="button" variant="secondary" disabled={!metaDirty || saveMeta.isPending} onClick={() => saveMeta.mutate()}>
                    Save suite details
                  </Button>
                ) : null}
                <p className="text-sm text-muted">{cases.data?.total ?? 0} cases in editor</p>
              </div>
              {isPublished ? (
                <Button onClick={duplicateSuite}>Create editable draft</Button>
              ) : (
                <Button variant="secondary" onClick={publishSuite}>
                  Publish version
                </Button>
              )}
            </div>
            {isPublished ? (
              <p className="rounded-xl border border-line bg-soft px-4 py-3 text-sm text-muted">
                Published and read-only. Click <strong>Create editable draft</strong> to copy cases into a new draft you can edit.
              </p>
            ) : (
              <p className="rounded-xl border border-brand/30 bg-soft px-4 py-3 text-sm text-muted">
                <strong className="text-ink">Editing draft</strong>
                {editorDirty ? " — unsaved case changes" : ""} — update cases below, save, then publish when ready.
              </p>
            )}

            {cases.isLoading ? <LoadingSkeleton /> : null}

            <div>
              <Label>Input mode</Label>
              <div className="inline-flex rounded-lg border border-line bg-soft p-1">
                <button
                  type="button"
                  disabled={isPublished}
                  className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                    inputMode === "interactive" ? "bg-white text-ink shadow-sm" : "text-muted"
                  }`}
                  onClick={() => switchMode("interactive")}
                >
                  Interactive
                </button>
                <button
                  type="button"
                  disabled={isPublished}
                  className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                    inputMode === "json" ? "bg-white text-ink shadow-sm" : "text-muted"
                  }`}
                  onClick={() => switchMode("json")}
                >
                  JSON paste
                </button>
              </div>
            </div>

            {inputMode === "json" ? (
              <>
                <div className="max-w-xs">
                  <Label>Upload format</Label>
                  <Select value={format} onChange={(event) => setFormat(event.target.value)} disabled={isPublished}>
                    <option value="json">JSON</option>
                    <option value="jsonl">JSONL</option>
                    <option value="csv">CSV</option>
                  </Select>
                </div>
                <TextArea
                  aria-label="Case content"
                  className="min-h-48 font-mono text-xs"
                  value={content}
                  onChange={(event) => {
                    markDirty();
                    setContent(event.target.value);
                  }}
                  disabled={isPublished}
                  placeholder='[{"name":"Capital","case_type":"single_turn","input":"...","expected":"..."}]'
                />
              </>
            ) : (
              <div className="space-y-4">
                {casesDraft.map((item, index) => (
                  <div key={index} className="space-y-3 rounded-xl border border-line p-4">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-medium">Case {index + 1}</p>
                      <Button
                        type="button"
                        variant="ghost"
                        disabled={isPublished || casesDraft.length === 1}
                        onClick={() => {
                          markDirty();
                          setCasesDraft((prev) => prev.filter((_, i) => i !== index));
                        }}
                      >
                        Remove
                      </Button>
                    </div>
                    <div className="grid gap-3 md:grid-cols-2">
                      <div>
                        <Label>Name</Label>
                        <Input
                          value={item.name}
                          disabled={isPublished}
                          onChange={(event) => updateCase(index, { name: event.target.value })}
                          placeholder="Case name"
                        />
                      </div>
                      <div>
                        <Label>Type</Label>
                        <Select
                          value={item.case_type}
                          disabled={isPublished}
                          onChange={(event) => {
                            const case_type = event.target.value as CaseDraft["case_type"];
                            updateCase(index, {
                              case_type,
                              turns:
                                case_type === "multi_turn"
                                  ? item.turns.length
                                    ? item.turns
                                    : [
                                        { user_message: "", expected_response: "" },
                                        { user_message: "", expected_response: "" },
                                      ]
                                  : [],
                            });
                          }}
                        >
                          <option value="single_turn">Single-turn</option>
                          <option value="multi_turn">Multi-turn</option>
                          <option value="hitl">HITL</option>
                        </Select>
                      </div>
                    </div>
                    {item.case_type === "multi_turn" ? (
                      <div className="space-y-3">
                        {item.turns.map((turn, turnIndex) => (
                          <div key={turnIndex} className="grid gap-2 rounded-lg bg-soft p-3 md:grid-cols-2">
                            <div>
                              <Label>{`Turn ${turnIndex + 1} user`}</Label>
                              <TextArea
                                value={turn.user_message}
                                disabled={isPublished}
                                onChange={(event) => updateTurn(index, turnIndex, { user_message: event.target.value })}
                              />
                            </div>
                            <div>
                              <Label>{`Turn ${turnIndex + 1} expected`}</Label>
                              <TextArea
                                value={turn.expected_response}
                                disabled={isPublished}
                                onChange={(event) => updateTurn(index, turnIndex, { expected_response: event.target.value })}
                              />
                            </div>
                          </div>
                        ))}
                        <Button
                          type="button"
                          variant="secondary"
                          disabled={isPublished}
                          onClick={() =>
                            updateCase(index, {
                              turns: [...item.turns, { user_message: "", expected_response: "" }],
                            })
                          }
                        >
                          Add turn
                        </Button>
                      </div>
                    ) : (
                      <div className="grid gap-3">
                        <div>
                          <Label>Input</Label>
                          <TextArea
                            value={item.input}
                            disabled={isPublished}
                            onChange={(event) => updateCase(index, { input: event.target.value })}
                            placeholder="User prompt / input"
                          />
                        </div>
                        <div>
                          <Label>Expected</Label>
                          <TextArea
                            value={item.expected}
                            disabled={isPublished}
                            onChange={(event) => updateCase(index, { expected: event.target.value })}
                            placeholder="Expected agent response"
                          />
                        </div>
                      </div>
                    )}
                    <div>
                      <Label>Tags (comma-separated)</Label>
                      <Input
                        value={item.tags}
                        disabled={isPublished}
                        onChange={(event) => updateCase(index, { tags: event.target.value })}
                        placeholder="regression, smoke"
                      />
                    </div>
                  </div>
                ))}
                <Button
                  type="button"
                  variant="secondary"
                  disabled={isPublished}
                  onClick={() => {
                    markDirty();
                    setCasesDraft((prev) => [...prev, emptyCase()]);
                  }}
                >
                  Add case
                </Button>
              </div>
            )}

            <div className="flex flex-wrap gap-2">
              {!isPublished ? (
                <>
                  <Button variant="secondary" onClick={previewCases}>
                    Preview
                  </Button>
                  <Button onClick={saveCases}>Save cases</Button>
                  <Button variant="secondary" onClick={publishSuite}>
                    Publish
                  </Button>
                </>
              ) : (
                <Button onClick={duplicateSuite}>Create editable draft</Button>
              )}
              {!isPublished ? (
                <Button variant="ghost" onClick={duplicateSuite}>
                  Duplicate as draft
                </Button>
              ) : null}
              <Button variant="danger" onClick={deleteSuite} disabled={Boolean(active?.is_demo)}>
                Delete
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
