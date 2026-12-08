import * as React from "react";

import { cn } from "@/lib/utils";

export const inputClass =
  "h-12 w-full rounded-[12px] border border-[#c9cfc6] bg-surface px-3.5 text-base text-charcoal-900 " +
  "placeholder:text-charcoal-600/70 transition-colors focus-visible:border-forest-700 focus-visible:outline-none " +
  "focus-visible:ring-3 focus-visible:ring-forest-700/20 aria-[invalid=true]:border-danger-700 " +
  "disabled:bg-soft-50 disabled:text-charcoal-600";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, type = "text", ...props }, ref) => (
    <input ref={ref} type={type} className={cn(inputClass, className)} {...props} />
  ),
);
Input.displayName = "Input";

export const NativeSelect = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, children, ...props }, ref) => (
    <select ref={ref} className={cn(inputClass, "appearance-auto pr-3", className)} {...props}>
      {children}
    </select>
  ),
);
NativeSelect.displayName = "NativeSelect";
