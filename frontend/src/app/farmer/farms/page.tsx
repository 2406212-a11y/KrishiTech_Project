"use client";

import { MapPin, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { EmptyState } from "@/components/kt/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, type DistrictRef, type StateRef } from "@/lib/api";

type UnitRef = { id: number; code: string; name: string; kind: string; confirmed: boolean };
type Plot = {
  id: string;
  name: string;
  area: string;
  area_unit_code: string;
  area_ha: string;
  soil_type: string;
  irrigation_method: string;
};
type Farm = {
  id: string;
  name: string;
  village: string | null;
  taluka: string | null;
  state_name: string;
  district_name: string;
  area_ha: string | null;
  plots: Plot[];
};

export default function FarmerFarmsPage() {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [areaUnits, setAreaUnits] = useState<UnitRef[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);

  // Create farm form
  const [name, setName] = useState("");
  const [states, setStates] = useState<StateRef[]>([]);
  const [districts, setDistricts] = useState<DistrictRef[]>([]);
  const [stateId, setStateId] = useState<number | "">("");
  const [districtId, setDistrictId] = useState<number | "">("");
  const [village, setVillage] = useState("");
  const [totalArea, setTotalArea] = useState("");
  const [areaUnitId, setAreaUnitId] = useState<number | "">("");

  useEffect(() => {
    api<StateRef[]>("/ref/public/states").then(setStates).catch(() => setStates([]));
  }, []);

  useEffect(() => {
    setDistricts([]);
    setDistrictId("");
    if (!stateId) return;
    api<DistrictRef[]>(`/ref/public/districts?state=${stateId}`).then(setDistricts).catch(() => setDistricts([]));
  }, [stateId]);

  // Add plot form per farm
  const [plotFarmId, setPlotFarmId] = useState<string | null>(null);
  const [plotName, setPlotName] = useState("");
  const [plotArea, setPlotArea] = useState("");
  const [plotUnitId, setPlotUnitId] = useState<number | "">("");
  const [soilType, setSoilType] = useState("laterite");
  const [irrigation, setIrrigation] = useState("rainfed");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [f, u] = await Promise.all([api<Farm[]>("/farms"), api<UnitRef[]>("/ref/units?kind=area")]);
      setFarms(f);
      setAreaUnits(u.filter((x) => x.confirmed));
      if (u.length > 0) {
        const acre = u.find((x) => x.code === "ACRE") ?? u[0];
        setAreaUnitId((prev) => (prev === "" ? acre.id : prev));
        setPlotUnitId((prev) => (prev === "" ? acre.id : prev));
      }
    } catch {
      toast.error("Could not load farms.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreateFarm(e: React.FormEvent) {
    e.preventDefault();
    if (!stateId || !districtId) {
      toast.error("Please select a state and district.");
      return;
    }
    try {
      await api("/farms", {
        method: "POST",
        json: {
          name,
          state_id: stateId,
          district_id: districtId,
          village: village || null,
          total_area: totalArea ? Number(totalArea) : null,
          area_unit_id: totalArea && areaUnitId ? Number(areaUnitId) : null,
        },
      });
      toast.success("Farm created.");
      setName("");
      setVillage("");
      setTotalArea("");
      setShowCreate(false);
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to create farm.");
    }
  }

  async function handleAddPlot(e: React.FormEvent, farmId: string) {
    e.preventDefault();
    try {
      await api(`/farms/${farmId}/plots`, {
        method: "POST",
        json: {
          name: plotName,
          area: Number(plotArea),
          area_unit_id: Number(plotUnitId),
          soil_type: soilType,
          irrigation_method: irrigation,
        },
      });
      toast.success("Plot added.");
      setPlotFarmId(null);
      setPlotName("");
      setPlotArea("");
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to add plot.");
    }
  }

  async function handleArchiveFarm(id: string) {
    try {
      await api(`/farms/${id}/archive`, { method: "POST" });
      toast.success("Farm archived.");
      await load();
    } catch {
      toast.error("Could not archive farm.");
    }
  }

  return (
    <>
      <PageHeader
        title="My farms & plots"
        eyebrow="Land parcels"
        actions={
          <Button onClick={() => setShowCreate((v) => !v)}>
            <Plus className="size-4" /> Add farm
          </Button>
        }
      />

      {showCreate && (
        <Card>
          <CardTitle>New farm</CardTitle>
          <form onSubmit={handleCreateFarm} className="mt-4 grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="farm-name">Farm name</Label>
              <Input id="farm-name" value={name} onChange={(e) => setName(e.target.value)} required placeholder="e.g. Zuari Valley Farm" />
            </div>
            <div>
              <Label htmlFor="farm-village">Village (optional)</Label>
              <Input id="farm-village" value={village} onChange={(e) => setVillage(e.target.value)} placeholder="e.g. Ponda" />
            </div>
            <div>
              <Label htmlFor="farm-state">State</Label>
              <select
                id="farm-state"
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={stateId}
                onChange={(e) => setStateId(e.target.value ? Number(e.target.value) : "")}
                required
              >
                <option value="">Choose state</option>
                {states.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label htmlFor="farm-district">District</Label>
              <select
                id="farm-district"
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={districtId}
                onChange={(e) => setDistrictId(e.target.value ? Number(e.target.value) : "")}
                required
                disabled={!stateId}
              >
                <option value="">Choose district</option>
                {districts.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label htmlFor="farm-area">Total area (optional)</Label>
              <Input id="farm-area" type="number" step="0.01" min="0.01" value={totalArea} onChange={(e) => setTotalArea(e.target.value)} />
            </div>
            <div>
              <Label htmlFor="farm-unit">Area unit</Label>
              <select
                id="farm-unit"
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={areaUnitId}
                onChange={(e) => setAreaUnitId(Number(e.target.value))}
              >
                {areaUnits.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.code})
                  </option>
                ))}
              </select>
            </div>
            <div className="flex gap-2 sm:col-span-2">
              <Button type="submit">Save farm</Button>
              <Button type="button" variant="ghost" onClick={() => setShowCreate(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {!loading && farms.length === 0 ? (
        <Card>
          <EmptyState
            icon={<MapPin className="size-6" />}
            title="No farms added yet"
            body="Add your first farm and its plots to start tracking crop cycles."
          />
        </Card>
      ) : (
        <div className="grid gap-5">
          {farms.map((f) => (
            <Card key={f.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <CardTitle>{f.name}</CardTitle>
                  <p className="text-sm text-charcoal-600">
                    {[f.village, f.district_name, f.state_name].filter(Boolean).join(", ")}
                    {f.area_ha ? ` · ${Number(f.area_ha).toFixed(2)} ha` : ""}
                  </p>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => setPlotFarmId(plotFarmId === f.id ? null : f.id)}>
                    <Plus className="size-4" /> Add plot
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => handleArchiveFarm(f.id)} aria-label="Archive farm">
                    <Trash2 className="size-4 text-charcoal-500" />
                  </Button>
                </div>
              </div>

              {plotFarmId === f.id && (
                <form onSubmit={(e) => handleAddPlot(e, f.id)} className="mt-4 grid gap-3 rounded-lg bg-cream-50 p-4 sm:grid-cols-3">
                  <div>
                    <Label>Plot name</Label>
                    <Input value={plotName} onChange={(e) => setPlotName(e.target.value)} required placeholder="North Terrace" />
                  </div>
                  <div>
                    <Label>Area</Label>
                    <Input type="number" step="0.01" min="0.01" value={plotArea} onChange={(e) => setPlotArea(e.target.value)} required />
                  </div>
                  <div>
                    <Label>Unit</Label>
                    <select
                      className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                      value={plotUnitId}
                      onChange={(e) => setPlotUnitId(Number(e.target.value))}
                    >
                      {areaUnits.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <Label>Soil type</Label>
                    <select
                      className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                      value={soilType}
                      onChange={(e) => setSoilType(e.target.value)}
                    >
                      {["laterite", "alluvial", "black", "red", "sandy", "loamy", "clay", "coastal_saline", "unknown"].map((s) => (
                        <option key={s} value={s}>
                          {s.replace("_", " ")}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <Label>Irrigation</Label>
                    <select
                      className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                      value={irrigation}
                      onChange={(e) => setIrrigation(e.target.value)}
                    >
                      {["rainfed", "drip", "sprinkler", "flood", "canal", "well", "other"].map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-end gap-2">
                    <Button type="submit" size="sm">
                      Save plot
                    </Button>
                  </div>
                </form>
              )}

              <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {f.plots.length === 0 ? (
                  <p className="text-sm text-charcoal-500">No plots yet. Add a plot to start a crop cycle.</p>
                ) : (
                  f.plots.map((p) => (
                    <div key={p.id} className="rounded-lg border border-border-subtle p-3">
                      <p className="font-semibold text-charcoal-900">{p.name}</p>
                      <p className="text-sm text-charcoal-600">
                        {p.area} {p.area_unit_code} ({Number(p.area_ha).toFixed(2)} ha)
                      </p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        <Badge tone="neutral">{p.soil_type.replace("_", " ")}</Badge>
                        <Badge tone="neutral">{p.irrigation_method}</Badge>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
