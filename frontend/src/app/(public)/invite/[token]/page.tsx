"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { applyServerErrors } from "@/components/kt/server-errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { api, type Me } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { password } from "@/schemas/auth";

const schema = z
  .object({ full_name: z.string().trim().min(2, { message: "Enter your full name." }), password, confirm_password: z.string() })
  .refine((v) => v.password === v.confirm_password, { path: ["confirm_password"], message: "Passwords do not match." });

export default function AcceptInvitePage() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const { setMe } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const me = await api<Me>(`/auth/invites/${encodeURIComponent(token)}/accept`, {
        json: { full_name: v.full_name, password: v.password },
      });
      setMe(me);
      router.replace("/admin");
    } catch (e) {
      setFormError(applyServerErrors(e, setError, ["full_name", "password"]));
    }
  });

  return (
    <Card className="gap-5 p-6 sm:p-8">
      <div className="flex flex-col gap-1">
        <p className="text-sm font-semibold text-gold-800">Admin invitation</p>
        <h1 className="text-[26px] font-semibold leading-9">Set up your admin account</h1>
        <p className="text-[15px] text-charcoal-600">This invitation works once and expires 48 hours after it was sent.</p>
      </div>
      {formError && <Alert tone="danger">{formError}</Alert>}
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        <FormField id="full_name" label="Full name" error={formState.errors.full_name?.message}>
          <Input autoComplete="name" {...register("full_name")} />
        </FormField>
        <FormField id="password" label="Password" error={formState.errors.password?.message}>
          <Input type="password" autoComplete="new-password" {...register("password")} />
        </FormField>
        <FormField id="confirm_password" label="Repeat password" error={formState.errors.confirm_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm_password")} />
        </FormField>
        <Button type="submit" block loading={formState.isSubmitting}>
          Create admin account
        </Button>
      </form>
    </Card>
  );
}
