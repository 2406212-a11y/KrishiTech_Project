"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { forgotSchema } from "@/schemas/auth";

export default function ForgotPasswordPage() {
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof forgotSchema>>({ resolver: zodResolver(forgotSchema) });

  const onSubmit = handleSubmit(async ({ identifier }) => {
    setError(null);
    try {
      await api("/auth/password/forgot", { json: { identifier } });
      setSentTo(identifier);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    }
  });

  if (sentTo) {
    return (
      <Card className="gap-4 p-6 sm:p-8">
        <Badge tone="info">Forgot password · step 2 of 3</Badge>
        <h1 className="text-[22px] font-semibold">Check your messages</h1>
        <p className="text-[15px] text-charcoal-600">
          If an account exists for <b className="text-charcoal-900">{sentTo}</b>, we have sent reset instructions to its
          verified email. The link expires in 30 minutes and works once.
        </p>
        <Alert tone="info">
          No verified email on your account? Ask a KrishiTech admin for a one-time reset link. Reset codes on WhatsApp will
          be added when WhatsApp linking is available.
        </Alert>
        <Button asChild variant="secondary">
          <Link href="/login">Back to sign in</Link>
        </Button>
      </Card>
    );
  }

  return (
    <Card className="gap-5 p-6 sm:p-8">
      <div className="flex flex-col gap-1">
        <h1 className="text-[26px] font-semibold leading-9">Forgot your password?</h1>
        <p className="text-[15px] text-charcoal-600">Enter the email or mobile number on your account.</p>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        <FormField id="identifier" label="Email or mobile number" error={formState.errors.identifier?.message}>
          <Input autoComplete="username" {...register("identifier")} />
        </FormField>
        <Button type="submit" block loading={formState.isSubmitting}>
          Send reset instructions
        </Button>
      </form>
      <Link href="/login" className="text-center text-sm font-semibold text-forest-700">
        Back to sign in
      </Link>
    </Card>
  );
}
