"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";

import { LocationFields } from "@/components/kt/location-fields";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { Input, NativeSelect } from "@/components/ui/input";
import { toast } from "@/components/ui/toaster";
import { api, ApiError, type Me } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BUSINESS_TYPES } from "@/schemas/auth";

type Values = Record<string, string | boolean | undefined>;

export function ProfileForm() {
  const { me, setMe } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const isFarmer = me?.role === "farmer";
  const { register, handleSubmit, setValue, watch, formState } = useForm<Values>({
    defaultValues: isFarmer
      ? {
          full_name: me?.full_name,
          village: me?.farmer?.village ?? "",
          taluka: me?.farmer?.taluka ?? "",
          farming_experience_years: me?.farmer?.farming_experience_years?.toString() ?? "",
          share_village_with_buyers: me?.farmer?.share_village_with_buyers ?? false,
        }
      : {
          full_name: me?.full_name,
          business_name: me?.buyer?.business_name,
          business_type: me?.buyer?.business_type,
          gstin: me?.buyer?.gstin ?? "",
        },
  });

  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    const body: Record<string, unknown> = {};
    for (const [k, val] of Object.entries(v)) {
      if (val === "" || val === undefined) continue;
      body[k] = ["state_id", "district_id", "farming_experience_years"].includes(k) ? Number(val) : val;
    }
    try {
      setMe(await api<Me>("/me/profile", { method: "PATCH", json: body }));
      toast.success("Profile saved.");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save. Please try again.");
    }
  });

  if (!me) return null;
  return (
    <Card>
      <CardTitle>{isFarmer ? "Your details" : "Business details"}</CardTitle>
      {error && <Alert tone="danger">{error}</Alert>}
      <form onSubmit={onSubmit} noValidate className="flex max-w-2xl flex-col gap-4">
        <FormField id="full_name" label={isFarmer ? "Full name" : "Contact person"}>
          <Input {...register("full_name")} />
        </FormField>
        {isFarmer ? (
          <>
            <LocationFields register={register} setValue={setValue} stateId={watch("state_id") as string | undefined} />
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField id="village" label="Village" optional>
                <Input {...register("village")} />
              </FormField>
              <FormField id="taluka" label="Taluka" optional>
                <Input {...register("taluka")} />
              </FormField>
            </div>
            <FormField id="farming_experience_years" label="Years of farming" optional>
              <Input type="number" min={0} max={80} inputMode="numeric" {...register("farming_experience_years")} />
            </FormField>
            <label className="flex items-start gap-3 text-sm">
              <input type="checkbox" className="mt-1 size-5 accent-forest-700" {...register("share_village_with_buyers")} />
              <span>
                <span className="font-semibold">Show my village to verified buyers</span>
                <br />
                <span className="text-charcoal-600">Off by default: buyers see only your district.</span>
              </span>
            </label>
          </>
        ) : (
          <>
            <FormField id="business_name" label="Business name">
              <Input {...register("business_name")} />
            </FormField>
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField id="business_type" label="Business type">
                <NativeSelect {...register("business_type")}>
                  {BUSINESS_TYPES.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </NativeSelect>
              </FormField>
              <FormField id="gstin" label="GSTIN" optional>
                <Input maxLength={15} {...register("gstin")} />
              </FormField>
            </div>
            <LocationFields register={register} setValue={setValue} stateId={watch("state_id") as string | undefined} />
          </>
        )}
        <Button type="submit" className="self-start" loading={formState.isSubmitting}>
          Save
        </Button>
      </form>
    </Card>
  );
}
