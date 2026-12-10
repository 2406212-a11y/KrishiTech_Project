"use client";

import { Plus, Sprout } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { EmptyState } from "@/components/kt/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";

type Farm = { id: string; name: string; plots: Array<{ id: string; name: string; area: string; area_unit_code: string; area_unit_id: number }> };
type CropRef = {
  id: number;
  name: string;
  category: string;
  default_lifecycle_type: string;
  allowed_lifecycle_types: string[];
  lifecycle_note: string | null;
};
type UnitRef = { id: number; code: string; name: string; kind: string; confirmed: boolean };
type CropCycle = {
  id: string;
  farm_name: string;
  plot_name: string;
  crop_name: string;
  lifecycle_type: string;
  season: string;
  sowing_date: string;
  current_season_label: string | null;
  reported_stage: string | null;
  estimated_stage: string | null;
  status: string;
};

export default function FarmerCropsPage() {
  const [cycles, setCycles] = useState<CropCycle[]>([]);
  const [farms, setFarms] = useState<Farm[]>([]);
  const [crops, setCrops] = useState<CropRef[]>([]);
  const [areaUnits, setAreaUnits] = useState<UnitRef[]>([]);
  const [showNew, setShowNew] = useState(false);

  const [plotId, setPlotId] = useState("");
  const [cropId, setCropId] = useState<number | "">("");
  const [lifecycleType, setLifecycleType] = useState("");
  const [season, setSeason] = useState("kharif");
  const [sowingDate, setSowingDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [area, setArea] = useState("1");
  const [areaUnitId, setAreaUnitId] = useState<number | "">("");
  const [seasonLabel, setSeasonLabel] = useState("");

  const load = useCallback(async () => {
    try {
      const [cy, f, cr, u] = await Promise.all([
        api<CropCycle[]>("/crop-cycles"),
        api<Farm[]>("/farms"),
        api<CropRef[]>("/ref/crops"),
        api<UnitRef[]>("/ref/units?kind=area"),
      ]);
      setCycles(cy);
      setFarms(f);
      setCrops(cr);
      setAreaUnits(u.filter((x) => x.confirmed));
      const allPlots = f.flatMap((farm) => farm.plots);
      if (allPlots.length > 0) setPlotId((prev) => prev || allPlots[0].id);
      if (cr.length > 0) {
        setCropId((prev) => {
          if (prev !== "") return prev;
          setLifecycleType(cr[0].default_lifecycle_type);
          return cr[0].id;
        });
      }
      if (u.length > 0) {
        const acre = u.find((x) => x.code === "ACRE") ?? u[0];
        setAreaUnitId((prev) => (prev === "" ? acre.id : prev));
      }
    } catch {
      toast.error("Could not load crop cycles.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const selectedCrop = crops.find((c) => c.id === cropId);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api("/crop-cycles", {
        method: "POST",
        json: {
          plot_id: plotId,
          crop_id: Number(cropId),
          lifecycle_type: lifecycleType || undefined,
          season,
          sowing_date: sowingDate,
          cultivated_area: Number(area),
          area_unit_id: Number(areaUnitId),
          current_season_label: lifecycleType === "perennial" && seasonLabel ? seasonLabel : null,
        },
      });
      toast.success("Crop cycle started.");
      setShowNew(false);
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not start crop cycle.");
    }
  }

  return (
    <>
      <PageHeader
        title="Crop cycles"
        eyebrow="Lifecycle tracking"
        actions={
          <Button onClick={() => setShowNew((v) => !v)}>
            <Plus className="size-4" /> Start crop cycle
          </Button>
        }
      />

      {showNew && (
        <Card>
          <CardTitle>Start a new crop cycle</CardTitle>
          <form onSubmit={handleCreate} className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <Label>Plot</Label>
              <select
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={plotId}
                onChange={(e) => setPlotId(e.target.value)}
                required
              >
                <option value="">Choose plot</option>
                {farms.flatMap((f) =>
                  f.plots.map((p) => (
                    <option key={p.id} value={p.id}>
                      {f.name} — {p.name} ({p.area} {p.area_unit_code})
                    </option>
                  )),
                )}
              </select>
              {farms.every((f) => f.plots.length === 0) && (
                <p className="mt-1 text-xs text-amber-700">
                  No plots found.{" "}
                  <Link href="/farmer/farms" className="font-semibold underline">
                    Add a farm &amp; plot first
                  </Link>
                  .
                </p>
              )}
            </div>
            <div>
              <Label>Crop</Label>
              <select
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={cropId}
                onChange={(e) => {
                  const id = Number(e.target.value);
                  setCropId(id);
                  const found = crops.find((c) => c.id === id);
                  if (found) setLifecycleType(found.default_lifecycle_type);
                }}
              >
                {crops.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.category})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label>Lifecycle behaviour</Label>
              <select
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={lifecycleType}
                onChange={(e) => setLifecycleType(e.target.value)}
              >
                {(selectedCrop?.allowed_lifecycle_types ?? []).map((lt) => (
                  <option key={lt} value={lt}>
                    {lt.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label>Sowing / planting date</Label>
              <Input type="date" value={sowingDate} onChange={(e) => setSowingDate(e.target.value)} required />
            </div>
            <div>
              <Label>Season</Label>
              <select
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={season}
                onChange={(e) => setSeason(e.target.value)}
              >
                {["kharif", "rabi", "summer", "perennial", "other"].map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <Label>Area</Label>
                <Input type="number" step="0.01" min="0.01" value={area} onChange={(e) => setArea(e.target.value)} required />
              </div>
              <div>
                <Label>Unit</Label>
                <select
                  className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                  value={areaUnitId}
                  onChange={(e) => setAreaUnitId(Number(e.target.value))}
                >
                  {areaUnits.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.code}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {lifecycleType === "perennial" && (
              <div>
                <Label>Current season label</Label>
                <Input value={seasonLabel} onChange={(e) => setSeasonLabel(e.target.value)} placeholder="e.g. 2026-27" />
              </div>
            )}
            <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-3">
              <Button type="submit">Create crop cycle</Button>
              <Button type="button" variant="ghost" onClick={() => setShowNew(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {cycles.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Sprout className="size-6" />}
            title="No crop cycles yet"
            body="Start a crop cycle on one of your plots to track progress, tasks, and harvests."
          />
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {cycles.map((c) => (
            <Link key={c.id} href={`/farmer/crops/${c.id}`}>
              <Card className="h-full transition hover:border-forest-600">
                <div className="flex items-center justify-between gap-2">
                  <Badge tone={c.status === "completed" || c.status === "retired" ? "neutral" : "success"}>
                    {c.status.replace(/_/g, " ")}
                  </Badge>
                  <span className="text-xs text-charcoal-500">{c.lifecycle_type.replace(/_/g, " ")}</span>
                </div>
                <CardTitle className="mt-2">
                  {c.crop_name} {c.current_season_label ? `(${c.current_season_label})` : ""}
                </CardTitle>
                <p className="mt-1 text-sm text-charcoal-600">
                  {c.farm_name} · {c.plot_name}
                </p>
                <p className="mt-2 text-xs text-charcoal-500">
                  Sown {c.sowing_date} · Stage: {(c.reported_stage || c.estimated_stage || "not recorded").replace(/_/g, " ")}
                </p>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
