import { cn } from "@/lib/utils";

export function StatTile({
  value,
  label,
  tone = "default",
}: {
  value: string | number;
  label: string;
  tone?: "default" | "harvest" | "warning";
}) {
  const color = { default: "text-charcoal-900", harvest: "text-gold-800", warning: "text-warning-700" }[tone];
  return (
    <div className="flex flex-col gap-0.5 rounded-[var(--radius-card)] border border-line bg-surface p-5 shadow-[var(--shadow-card)]">
      <span className={cn("tabular text-3xl font-bold", color)}>{value}</span>
      <span className="text-sm text-charcoal-600">{label}</span>
    </div>
  );
}
