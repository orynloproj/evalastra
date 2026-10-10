import { cn } from "../lib/utils";

const tones: Record<string, string> = {
  passed: "bg-emerald-50 text-ok",
  completed: "bg-emerald-50 text-ok",
  active: "bg-soft text-brand",
  published: "bg-soft text-brand",
  synced: "bg-cyan-50 text-cyan",
  running: "bg-soft text-brand",
  pending: "bg-amber-50 text-warn",
  waiting_for_human: "bg-amber-50 text-warn",
  draft: "bg-slate-100 text-muted",
  failed: "bg-red-50 text-danger",
  error: "bg-red-50 text-danger",
  cancelled: "bg-slate-100 text-muted",
  unscored: "bg-slate-100 text-muted",
  local: "bg-soft text-brand",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={cn("inline-flex rounded-full px-2.5 py-1 text-xs font-medium capitalize", tones[status] ?? "bg-slate-100 text-muted")}>
      {status.replace(/_/g, " ")}
    </span>
  );
}
