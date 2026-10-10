import { StatusBadge } from "./StatusBadge";

export function TraceTimeline({
  turns,
}: {
  turns: Array<{ turn_index: number; status: string; latency_ms?: number | null; normalized_response?: string | null }>;
}) {
  return (
    <ol className="space-y-3">
      {turns.map((turn) => (
        <li key={turn.turn_index} className="rounded-xl border border-line bg-white p-4">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium">Turn {turn.turn_index + 1}</p>
            <StatusBadge status={turn.status} />
          </div>
          <p className="mt-2 text-sm text-muted">{turn.normalized_response || "No normalized response"}</p>
          <p className="mt-1 text-xs text-muted">{turn.latency_ms ?? "—"} ms</p>
        </li>
      ))}
    </ol>
  );
}
