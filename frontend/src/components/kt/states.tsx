import { AlertCircle, Sprout } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function EmptyState({
  icon,
  title,
  body,
  action,
  className,
}: {
  icon?: ReactNode;
  title: string;
  body?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center gap-3 rounded-[var(--radius-card)] border border-dashed border-[#c9d6c4] bg-soft-50 px-6 py-10 text-center",
        className,
      )}
    >
      <span className="flex size-12 items-center justify-center rounded-full bg-soft-100 text-forest-700" aria-hidden>
        {icon ?? <Sprout className="size-6" />}
      </span>
      <p className="text-base font-semibold">{title}</p>
      {body && <div className="max-w-md text-sm text-charcoal-600">{body}</div>}
      {action}
    </div>
  );
}

export function ErrorState({
  title = "We couldn't load this",
  message,
  requestId,
  onRetry,
}: {
  title?: string;
  message?: string;
  requestId?: string;
  onRetry?: () => void;
}) {
  return (
    <div role="alert" className="flex flex-col items-center gap-3 rounded-[var(--radius-card)] border border-[#f5c7c2] bg-danger-50 px-6 py-8 text-center">
      <AlertCircle className="size-7 text-danger-700" aria-hidden />
      <p className="font-semibold text-danger-700">{title}</p>
      {message && <p className="max-w-md text-sm text-[#7a1f17]">{message}</p>}
      {requestId && <p className="text-xs text-[#7a1f17]/80">Reference: {requestId}</p>}
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}
