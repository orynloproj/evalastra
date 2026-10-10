import { percent } from "../lib/utils";
import type { Report } from "../types/api";
import { MetricCard } from "./MetricCard";
import { StatusBadge } from "./StatusBadge";

export function ReportSummary({ report }: { report: Report }) {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <StatusBadge status={report.release_gate.passed ? "passed" : "failed"} />
        <p className="text-sm text-muted">{report.release_gate.reasons.join(", ") || "Release gate passed"}</p>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        <MetricCard label="Overall success" value={percent(report.overall_success_rate)} hint="Passed cases / scheduled cases" />
        <MetricCard label="Single-turn" value={percent(report.single_turn.success_rate)} />
        <MetricCard label="Multi-turn" value={percent(report.multi_turn.success_rate)} />
        <MetricCard label="HITL" value={percent(report.hitl.success_rate)} />
        <MetricCard label="Endpoint reliability" value={percent(report.endpoint_reliability)} />
        <MetricCard label="Turn accuracy" value={percent(report.turn_accuracy.rate)} />
      </div>
    </div>
  );
}
