import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import * as React from "react";

import { cn } from "@/lib/utils";

const tones = {
  info: { cls: "bg-info-50 text-[#1f3f66] border-[#c8daf0]", Icon: Info },
  success: { cls: "bg-soft-100 text-forest-800 border-[#cfe3c8]", Icon: CheckCircle2 },
  warning: { cls: "bg-warning-50 text-[#7a3a06] border-[#f3d6b5]", Icon: AlertTriangle },
  danger: { cls: "bg-danger-50 text-danger-700 border-[#f5c7c2]", Icon: XCircle },
} as const;

export function Alert({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: keyof typeof tones;
  title?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  const { cls, Icon } = tones[tone];
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cn("flex gap-3 rounded-[14px] border p-4", cls, className)}>
      <Icon className="mt-0.5 size-5 shrink-0" aria-hidden />
      <div className="flex flex-col gap-1 text-sm">
        {title && <p className="font-semibold">{title}</p>}
        {children}
      </div>
    </div>
  );
}
