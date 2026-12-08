"use client";

import { Toaster as Sonner } from "sonner";

export function Toaster() {
  return (
    <Sonner
      position="top-center"
      toastOptions={{
        classNames: {
          toast: "rounded-[14px] border border-line shadow-[var(--shadow-raised)] font-sans",
          title: "font-semibold",
        },
      }}
    />
  );
}

export { toast } from "sonner";
