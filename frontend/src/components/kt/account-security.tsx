"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { MonitorSmartphone } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { applyServerErrors } from "@/components/kt/server-errors";
import { ErrorState } from "@/components/kt/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { CardSkeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { api, ApiError } from "@/lib/api";
import { password } from "@/schemas/auth";

const schema = z
  .object({ current_password: z.string().min(1, { message: "Enter your current password." }), new_password: password, confirm_password: z.string() })
  .refine((v) => v.new_password === v.confirm_password, { path: ["confirm_password"], message: "Passwords do not match." });

export function ChangePasswordCard() {
  const { register, handleSubmit, setError, reset, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  const onSubmit = handleSubmit(async (v) => {
    try {
      await api("/auth/password", { json: { current_password: v.current_password, new_password: v.new_password } });
      reset();
      toast.success("Password changed. Other devices were signed out.");
    } catch (e) {
      if (e instanceof ApiError && e.code === "wrong_password") setError("current_password", { message: e.message });
      else {
        const msg = applyServerErrors(e, setError, []);
        if (msg) setError("new_password", { message: msg });
      }
    }
  });
  const e = formState.errors;
  return (
    <Card>
      <CardTitle>Change password</CardTitle>
      <form onSubmit={onSubmit} noValidate className="flex max-w-md flex-col gap-4">
        <FormField id="current_password" label="Current password" error={e.current_password?.message}>
          <Input type="password" autoComplete="current-password" {...register("current_password")} />
        </FormField>
        <FormField id="new_password" label="New password" error={e.new_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("new_password")} />
        </FormField>
        <FormField id="confirm_password" label="Repeat new password" error={e.confirm_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm_password")} />
        </FormField>
        <Button type="submit" className="self-start" loading={formState.isSubmitting}>
          Change password
        </Button>
      </form>
    </Card>
  );
}

type SessionRow = { id: string; created_at: string; last_seen_at: string; user_agent: string | null; current: boolean };

export function SessionsCard() {
  const [rows, setRows] = useState<SessionRow[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const load = useCallback(() => {
    setError(null);
    api<SessionRow[]>("/auth/sessions").then(setRows).catch((e) => setError(e));
  }, []);
  useEffect(load, [load]);

  async function revoke(id: string) {
    await api(`/auth/sessions/${id}`, { method: "DELETE" });
    toast.success("Device signed out.");
    load();
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Signed-in devices</CardTitle>
          <CardDescription>Sign out any device you don&apos;t recognise.</CardDescription>
        </div>
      </CardHeader>
      {error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={load} />
      ) : !rows ? (
        <CardSkeleton lines={2} />
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {rows.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="flex items-center gap-3">
                <MonitorSmartphone className="size-5 text-charcoal-600" aria-hidden />
                <div className="flex flex-col">
                  <span className="text-sm font-medium">{(s.user_agent ?? "Unknown device").slice(0, 60)}</span>
                  <span className="text-xs text-charcoal-600">
                    Signed in {new Date(s.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}
                  </span>
                </div>
              </div>
              {s.current ? (
                <Badge tone="success">This device</Badge>
              ) : (
                <Button variant="secondary" size="sm" onClick={() => revoke(s.id)}>
                  Sign out
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
