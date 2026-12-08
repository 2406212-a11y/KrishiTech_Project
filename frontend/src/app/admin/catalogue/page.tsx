"use client";

import { useCallback, useEffect, useState } from "react";

import { LIFECYCLE_LABEL, LifecycleBadge } from "@/components/kt/data-badges";
import { PageHeader } from "@/components/kt/page-header";
import { ErrorState } from "@/components/kt/states";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { FormField } from "@/components/ui/form-field";
import { Input, NativeSelect } from "@/components/ui/input";
import { CardSkeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { api, ApiError } from "@/lib/api";

type Crop = {
  id: number; name: string; category: string; default_lifecycle_type: string; allowed_lifecycle_types: string[];
  lifecycle_note: string | null; default_unit_code: string;
};
const TYPES = Object.keys(LIFECYCLE_LABEL);

export default function CataloguePage() {
  const [crops, setCrops] = useState<Crop[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [editing, setEditing] = useState<Crop | null>(null);
  const load = useCallback(() => {
    setError(null);
    api<Crop[]>("/ref/crops").then(setCrops).catch(setError);
  }, []);
  useEffect(load, [load]);

  return (
    <>
      <PageHeader title="Crops & lifecycle" description="How each crop's cycles behave. Changes apply to crop cycles created afterwards; existing cycles keep their own type." />
      <Alert tone="info">
        These defaults are an initial classification for review by the team&apos;s agronomy lead. Farmers can pick any allowed type
        when they add a crop (for example banana grown as a single crop without ratoon).
      </Alert>
      <Card>
        {error ? (
          <ErrorState message={error.message} onRetry={load} />
        ) : !crops ? (
          <CardSkeleton lines={6} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead className="text-charcoal-600">
                <tr><th className="py-2 pr-3">Crop</th><th className="pr-3">Default</th><th className="pr-3">Farmers may choose</th><th className="pr-3">Unit</th><th className="sr-only">Edit</th></tr>
              </thead>
              <tbody>
                {crops.map((c) => (
                  <tr key={c.id} className="border-t border-line">
                    <td className="py-3 pr-3 font-medium">{c.name}<span className="block text-xs font-normal capitalize text-charcoal-600">{c.category}</span></td>
                    <td className="pr-3"><LifecycleBadge type={c.default_lifecycle_type} /></td>
                    <td className="pr-3 text-charcoal-600">{c.allowed_lifecycle_types.map((t) => LIFECYCLE_LABEL[t]).join(", ")}</td>
                    <td className="pr-3 text-charcoal-600">{c.default_unit_code}</td>
                    <td className="text-right"><Button variant="ghost" size="sm" onClick={() => setEditing(c)}>Edit</Button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Dialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)}>
        {editing && <EditLifecycle crop={editing} onDone={() => { setEditing(null); load(); }} />}
      </Dialog>
    </>
  );
}

function EditLifecycle({ crop, onDone }: { crop: Crop; onDone: () => void }) {
  const [allowed, setAllowed] = useState<string[]>(crop.allowed_lifecycle_types);
  const [def, setDef] = useState(crop.default_lifecycle_type);
  const [note, setNote] = useState(crop.lifecycle_note ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await api(`/admin/crops/${crop.id}`, { method: "PATCH", json: { allowed_lifecycle_types: allowed, default_lifecycle_type: def, lifecycle_note: note || null } });
      toast.success(`${crop.name} updated.`);
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <DialogContent title={`${crop.name}: lifecycle`} description="Only crop cycles created after this change use the new settings.">
      {error && <Alert tone="danger">{error}</Alert>}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-semibold">Farmers may choose</legend>
        {TYPES.map((t) => (
          <label key={t} className="flex items-center gap-3 text-sm">
            <input type="checkbox" className="size-5 accent-forest-700" checked={allowed.includes(t)}
              onChange={(e) => setAllowed((a) => (e.target.checked ? [...a, t] : a.filter((x) => x !== t)))} />
            {LIFECYCLE_LABEL[t]}
          </label>
        ))}
      </fieldset>
      <FormField id="default" label="Default for new cycles" error={!allowed.includes(def) ? "The default must be one of the allowed types." : undefined}>
        <NativeSelect value={def} onChange={(e) => setDef(e.target.value)}>
          {TYPES.map((t) => <option key={t} value={t}>{LIFECYCLE_LABEL[t]}</option>)}
        </NativeSelect>
      </FormField>
      <FormField id="note" label="Note" optional>
        <Input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </FormField>
      <Button onClick={save} loading={saving} disabled={allowed.length === 0 || !allowed.includes(def)}>Save</Button>
    </DialogContent>
  );
}
