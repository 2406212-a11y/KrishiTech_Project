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
import { Input, NativeSelect } from "@/components/ui/input";
import { api, type Me } from "@/lib/api";
import { useAuth, useRedirectIfSignedIn } from "@/lib/auth";
import { BUSINESS_TYPES, registerBuyerSchema, type RegisterBuyerValues } from "@/schemas/auth";

const FIELDS = ["full_name", "email", "phone", "business_name", "business_type", "gstin", "password", "confirm_password", "state_id", "district_id"];

export default function RegisterBuyerPage() {
  useRedirectIfSignedIn();
  const router = useRouter();
  const { setMe } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, setError, setValue, watch, formState } = useForm<RegisterBuyerValues>({
    resolver: zodResolver(registerBuyerSchema),
    defaultValues: { business_type: "retailer" },
  });

  const onSubmit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      const me = await api<Me>("/auth/register/buyer", {
        json: {
          full_name: v.full_name,
          email: v.email,
          password: v.password,
          phone: v.phone || undefined,
          business_name: v.business_name,
          business_type: v.business_type,
          gstin: v.gstin ? v.gstin.toUpperCase() : undefined,
          state_id: v.state_id ? Number(v.state_id) : undefined,
          district_id: v.district_id ? Number(v.district_id) : undefined,
        },
      });
      setMe(me);
      router.replace("/buyer");
    } catch (e) {
      setFormError(applyServerErrors(e, setError, FIELDS));
    }
  });

  const e = formState.errors;
  return (
    <Card className="gap-5 p-6 sm:p-8">
      <div className="flex flex-col gap-1">
        <p className="text-sm font-semibold text-gold-800">Buyer business account</p>
        <h1 className="text-[26px] font-semibold leading-9">Register your business</h1>
        <p className="text-[15px] text-charcoal-600">
          A KrishiTech admin verifies each buyer before they can contact farmers. You can browse crops and prices meanwhile.
        </p>
      </div>
      {formError && <Alert tone="danger">{formError}</Alert>}
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        <FormField id="business_name" label="Business name" error={e.business_name?.message}>
          <Input autoComplete="organization" {...register("business_name")} />
        </FormField>
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField id="business_type" label="Business type" error={e.business_type?.message}>
            <NativeSelect {...register("business_type")}>
              {BUSINESS_TYPES.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </NativeSelect>
          </FormField>
          <FormField id="gstin" label="GSTIN" optional error={e.gstin?.message}>
            <Input autoCapitalize="characters" maxLength={15} {...register("gstin")} />
          </FormField>
        </div>
        <FormField id="full_name" label="Contact person" error={e.full_name?.message}>
          <Input autoComplete="name" {...register("full_name")} />
        </FormField>
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField id="email" label="Email" hint="Used to sign in." error={e.email?.message}>
            <Input type="email" autoComplete="email" {...register("email")} />
          </FormField>
          <FormField id="phone" label="Mobile" optional error={e.phone?.message}>
            <Input type="tel" inputMode="tel" autoComplete="tel" {...register("phone")} />
          </FormField>
        </div>
        <LocationFields register={register} setValue={setValue} stateId={watch("state_id")} />
        <FormField id="password" label="Password" hint="At least 8 characters. Avoid common words and your email name." error={e.password?.message}>
          <Input type="password" autoComplete="new-password" {...register("password")} />
        </FormField>
        <FormField id="confirm_password" label="Repeat password" error={e.confirm_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm_password")} />
        </FormField>
        <Button type="submit" block loading={formState.isSubmitting}>
          Create buyer account
        </Button>
      </form>
      <p className="text-center text-sm text-charcoal-600">
        Growing crops? <Link className="font-semibold text-forest-700" href="/register/farmer">Register as a farmer</Link>
        {" · "}
        <Link className="font-semibold text-forest-700" href="/login">Sign in</Link>
      </p>
    </Card>
  );
}
