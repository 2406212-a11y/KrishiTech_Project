"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { LocationFields } from "@/components/kt/location-fields";
import { applyServerErrors } from "@/components/kt/server-errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { api, type Me } from "@/lib/api";
import { useAuth, useRedirectIfSignedIn } from "@/lib/auth";
import { registerFarmerSchema, type RegisterFarmerValues } from "@/schemas/auth";

const FIELDS = ["full_name", "phone", "email", "password", "confirm_password", "state_id", "district_id", "village"];

export default function RegisterFarmerPage() {
  useRedirectIfSignedIn();
  const router = useRouter();
  const { setMe } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, setValue, watch, formState } = useForm<RegisterFarmerValues>({
    resolver: zodResolver(registerFarmerSchema),
  });

  const onSubmit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const me = await api<Me>("/auth/register/farmer", {
        json: {
          full_name: v.full_name,
          phone: v.phone,
          password: v.password,
          email: v.email || undefined,
          state_id: v.state_id ? Number(v.state_id) : undefined,
          district_id: v.district_id ? Number(v.district_id) : undefined,
          village: v.village || undefined,
        },
      });
      setMe(me);
      router.replace("/farmer");
    } catch (e) {
      setFormError(applyServerErrors(e, setError, FIELDS));
    }
  });

  const e = formState.errors;
  return (
    <Card className="gap-5 p-6 sm:p-8">
      <div className="flex flex-col gap-1">
        <p className="text-sm font-semibold text-forest-700">Farmer account</p>
        <h1 className="text-[26px] font-semibold leading-9">Create your account</h1>
        <p className="text-[15px] text-charcoal-600">Only name, mobile and password are needed now. Add your farm next.</p>
      </div>
      {formError && <Alert tone="danger">{formError}</Alert>}
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        <FormField id="full_name" label="Full name" error={e.full_name?.message}>
          <Input autoComplete="name" {...register("full_name")} />
        </FormField>
        <FormField id="phone" label="Mobile number" hint="Used to sign in. Email is optional." error={e.phone?.message}>
          <Input type="tel" inputMode="tel" autoComplete="tel" placeholder="98765 43210" {...register("phone")} />
        </FormField>
        <FormField id="email" label="Email" optional error={e.email?.message}>
          <Input type="email" autoComplete="email" {...register("email")} />
        </FormField>
        <LocationFields register={register} setValue={setValue} stateId={watch("state_id")} />
        <FormField id="village" label="Village" optional error={e.village?.message}>
          <Input {...register("village")} />
        </FormField>
        <FormField id="password" label="Password" hint="At least 8 characters. Avoid common words and your phone number." error={e.password?.message}>
          <Input type="password" autoComplete="new-password" {...register("password")} />
        </FormField>
        <FormField id="confirm_password" label="Repeat password" error={e.confirm_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm_password")} />
        </FormField>
        <Button type="submit" block loading={formState.isSubmitting}>
          Create farmer account
        </Button>
      </form>
      <p className="text-center text-sm text-charcoal-600">
        Buying produce for a business? <Link className="font-semibold text-forest-700" href="/register/buyer">Register as a buyer</Link>
        {" · "}
        <Link className="font-semibold text-forest-700" href="/login">Sign in</Link>
      </p>
    </Card>
  );
}
