import { StatusBadge } from "./StatusBadge";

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
}) {
  return (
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
  );
}
