"use client";

import { useEffect, useState } from "react";
import type { UseFormRegister, UseFormSetValue } from "react-hook-form";

import { FormField } from "@/components/ui/form-field";
import { NativeSelect } from "@/components/ui/input";
import { api, type DistrictRef, type StateRef } from "@/lib/api";

/** State + district selects fed by the public reference endpoints (active states only). */
export function LocationFields({
  register,
  setValue,
  stateId,
}: {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  register: UseFormRegister<any>;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  setValue: UseFormSetValue<any>;
  stateId?: string;
}) {
  const [states, setStates] = useState<StateRef[]>([]);
  const [districts, setDistricts] = useState<DistrictRef[]>([]);

  useEffect(() => {
    api<StateRef[]>("/ref/public/states").then(setStates).catch(() => setStates([]));
  }, []);

  useEffect(() => {
    setDistricts([]);
    setValue("district_id", "");
    if (!stateId) return;
    api<DistrictRef[]>(`/ref/public/districts?state=${stateId}`).then(setDistricts).catch(() => setDistricts([]));
  }, [stateId, setValue]);

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <FormField id="state_id" label="State" optional>
        <NativeSelect {...register("state_id")} defaultValue="">
          <option value="">Choose state</option>
          {states.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </NativeSelect>
      </FormField>
      <FormField id="district_id" label="District" optional>
        <NativeSelect {...register("district_id")} defaultValue="" disabled={!stateId || districts.length === 0}>
          <option value="">{stateId ? "Choose district" : "Choose a state first"}</option>
          {districts.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </NativeSelect>
      </FormField>
    </div>
  );
}
