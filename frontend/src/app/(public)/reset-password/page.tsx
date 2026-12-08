"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { applyServerErrors } from "@/components/kt/server-errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { CardSkeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { resetSchema } from "@/schemas/auth";

type Values = z.infer<typeof resetSchema>;

function ResetForm() {
  const token = useSearchParams().get("token") ?? "";
  const router = useRouter();
  const { setMe } = useAuth();
  const [state, setState] = useState<"checking" | "valid" | "invalid">("checking");
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<Values>({ resolver: zodResolver(resetSchema) });

  useEffect(() => {
    if (!token) return setState("invalid");
    api("/auth/password/reset/verify", { json: { token } })
      .then(() => setState("valid"))
      .catch(() => setState("invalid"));
  }, [token]);

  const onSubmit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      await api("/auth/password/reset", { json: { token, new_password: v.new_password } });
      setMe(null);
      router.replace("/login?reset=done");
    } catch (e) {
      const msg = applyServerErrors(e, setError, []);
      if (msg?.toLowerCase().includes("password")) setError("new_password", { message: msg });
      else setFormError(msg);
    }
  });

  if (state === "checking") return <CardSkeleton />;
  if (state === "invalid")
    return (
      <Card className="gap-4 p-6 sm:p-8">
        <h1 className="text-[22px] font-semibold">This link has expired</h1>
        <p className="text-[15px] text-charcoal-600">Reset links work once and expire. Ask for a new one.</p>
        <Button asChild>
          <Link href="/forgot-password">Request a new link</Link>
        </Button>
      </Card>
    );

  return (
    <Card className="gap-5 p-6 sm:p-8">
      <div className="flex flex-col gap-1">
        <h1 className="text-[26px] font-semibold leading-9">Choose a new password</h1>
        <p className="text-[15px] text-charcoal-600">You will be signed out on all devices and asked to sign in again.</p>
      </div>
      {formError && <Alert tone="danger">{formError}</Alert>}
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        <FormField id="new_password" label="New password" hint="At least 8 characters." error={formState.errors.new_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("new_password")} />
        </FormField>
        <FormField id="confirm_password" label="Repeat new password" error={formState.errors.confirm_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm_password")} />
        </FormField>
        <Button type="submit" block loading={formState.isSubmitting}>
          Save new password
        </Button>
      </form>
    </Card>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<CardSkeleton />}>
      <ResetForm />
    </Suspense>
  );
}
