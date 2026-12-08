"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useForm } from "react-hook-form";

import { applyServerErrors } from "@/components/kt/server-errors";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { api, homeFor, type Me } from "@/lib/api";
import { useAuth, useRedirectIfSignedIn } from "@/lib/auth";
import { loginSchema, type LoginValues } from "@/schemas/auth";

function safeNext(next: string | null, me: Me) {
  // Only same-site paths inside the user's own area.
  return next && next.startsWith(`/${me.role}`) && !next.startsWith("//") ? next : homeFor(me.role);
}

function LoginForm() {
  useRedirectIfSignedIn();
  const router = useRouter();
  const params = useSearchParams();
  const { setMe } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, formState } = useForm<LoginValues>({ resolver: zodResolver(loginSchema) });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      const me = await api<Me>("/auth/login", { json: values });
      setMe(me);
      router.replace(safeNext(params.get("next"), me));
    } catch (e) {
      setFormError(applyServerErrors(e, setError, ["identifier", "password"]));
    }
  });

  return (
    <>
      <Card className="gap-5 p-6 sm:p-8">
        <div className="flex flex-col gap-1">
          <h1 className="text-[26px] font-semibold leading-9">Sign in</h1>
          <p className="text-[15px] text-charcoal-600">Use the email or mobile number you registered with.</p>
        </div>
        {params.get("reset") === "done" && (
          <Alert tone="success" title="Password changed">
            Sign in with your new password.
          </Alert>
        )}
        {formError && <Alert tone="danger">{formError}</Alert>}
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
          <FormField id="identifier" label="Email or mobile number" error={formState.errors.identifier?.message}>
            <Input autoComplete="username" inputMode="email" {...register("identifier")} />
          </FormField>
          <FormField id="password" label="Password" error={formState.errors.password?.message}>
            <Input type="password" autoComplete="current-password" {...register("password")} />
          </FormField>
          <div className="flex justify-end">
            <Link href="/forgot-password" className="text-[15px] font-semibold text-forest-700 hover:underline">
              Forgot password?
            </Link>
          </div>
          <Button type="submit" block loading={formState.isSubmitting}>
            Sign in
          </Button>
        </form>
      </Card>
      <section className="flex flex-col gap-3" aria-labelledby="new-here">
        <h2 id="new-here" className="text-[15px] font-semibold">
          New to KrishiTech? Choose how you will use it
        </h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <Card className="gap-3 p-5">
            <Badge tone="success">Farmer</Badge>
            <p className="font-semibold">I grow crops</p>
            <p className="text-sm text-charcoal-600">Farms, crop tracking, prices, buyer offers, WhatsApp.</p>
            <Button asChild variant="secondary" size="sm" block>
              <Link href="/register/farmer">Register as farmer</Link>
            </Button>
          </Card>
          <Card className="gap-3 p-5">
            <Badge tone="harvest">Buyer</Badge>
            <p className="font-semibold">I buy produce</p>
            <p className="text-sm text-charcoal-600">Business account. Offers open after admin verification.</p>
            <Button asChild variant="secondary" size="sm" block>
              <Link href="/register/buyer">Register as buyer</Link>
            </Button>
          </Card>
        </div>
        <p className="text-[13px] text-charcoal-600">
          Admin accounts are created only by invitation. There is no admin option at registration.
        </p>
      </section>
    </>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
