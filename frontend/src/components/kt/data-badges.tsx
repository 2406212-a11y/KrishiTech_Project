import { Badge } from "@/components/ui/badge";

/** Data-honesty markers (UI_DESIGN_SYSTEM.md principle 2). */
export function SimulatedBadge({ label = "Demo data" }: { label?: string }) {
  return <Badge tone="simulated">{label}</Badge>;
}

export function EstimateBadge() {
  return <Badge tone="harvest">Estimate</Badge>;
}

export function SourceLine({ source, reportedDate, stale }: { source: string; reportedDate: string; stale?: boolean }) {
  return (
    <p className="text-xs text-charcoal-600">
      Reported {reportedDate} · {source}
      {stale && <span className="ml-1 font-semibold text-warning-700">· may be out of date</span>}
    </p>
  );
}

export const LIFECYCLE_LABEL: Record<string, string> = {
  annual_single_harvest: "Single harvest",
  annual_multi_harvest: "Multiple pickings",
  perennial: "Perennial",
};

export function LifecycleBadge({ type }: { type: string }) {
  return <Badge tone="harvest">{LIFECYCLE_LABEL[type] ?? type}</Badge>;
}
