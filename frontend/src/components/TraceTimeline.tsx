import { StatusBadge } from "./StatusBadge";
import type { Trajectory, TrajectoryStep } from "../types/api";

function JsonBlock({ label, value }: { label: string; value: unknown }) {
  const text =
    value === null || value === undefined
      ? "—"
      : typeof value === "string"
        ? value
        : JSON.stringify(value, null, 2);
  return (
    <div className="mt-3">
      <p className="text-xs font-medium uppercase tracking-wide text-muted">{label}</p>
      <pre className="mt-1 max-h-64 overflow-auto rounded-lg bg-page p-3 text-xs text-ink">{text}</pre>
    </div>
  );
}

export function TraceTimeline({
  turns,
  trajectory,
  langfusePullStatus,
}: {
  turns: Array<{
    turn_index: number;
    status: string;
    latency_ms?: number | null;
    normalized_response?: string | null;
    request?: unknown;
    response?: unknown;
    error_message?: string | null;
  }>;
  trajectory?: Trajectory | null;
  langfusePullStatus?: string | null;
}) {
  const steps: TrajectoryStep[] = (trajectory?.steps ?? []).filter((step) => step.type !== "message");
  return (
    <div className="space-y-4">
      {langfusePullStatus ? (
        <p className="text-xs text-muted">
          Agent Langfuse pull: <StatusBadge status={langfusePullStatus} />
          {trajectory?.trace_id ? <span className="ml-2 font-mono">{trajectory.trace_id}</span> : null}
        </p>
      ) : null}
      <ol className="space-y-3">
        {turns.map((turn) => (
          <li key={turn.turn_index} className="rounded-xl border border-line bg-white p-4">
            <div className="flex items-center justify-between gap-3">
              <p className="text-sm font-medium">Turn {turn.turn_index + 1}</p>
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted">{turn.latency_ms ?? "—"} ms</span>
                <StatusBadge status={turn.status} />
              </div>
            </div>
            {turn.error_message ? <p className="mt-2 text-sm text-danger">{turn.error_message}</p> : null}
            <p className="mt-2 text-sm">
              <span className="text-muted">Normalized response: </span>
              {turn.normalized_response || "—"}
            </p>
            <JsonBlock label="Request" value={turn.request} />
            <JsonBlock label="Response" value={turn.response} />
          </li>
        ))}
      </ol>
      {steps.length ? (
        <div>
          <h3 className="mb-2 text-sm font-semibold">Trajectory steps (agent Langfuse)</h3>
          <ol className="space-y-2">
            {steps.map((step) => (
              <li key={step.id} className="rounded-xl border border-dashed border-line bg-page p-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-medium">{step.name}</p>
                  <StatusBadge status={step.type} />
                </div>
                {step.latency_ms != null ? <p className="mt-1 text-xs text-muted">{step.latency_ms} ms</p> : null}
                <JsonBlock label="Input" value={step.input} />
                <JsonBlock label="Output" value={step.output} />
              </li>
            ))}
          </ol>
        </div>
      ) : null}
    </div>
  );
}
