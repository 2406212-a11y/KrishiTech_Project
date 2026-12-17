"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { HarvestWindowPlanner, type PlannerCycle } from "@/components/kt/harvest-window-planner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";

type UnitRef = { id: number; code: string; name: string; kind: string; confirmed: boolean };
type CycleDetail = PlannerCycle & {
  id: string;
  crop_name: string;
  farm_name: string;
  plot_name: string;
  lifecycle_type: string;
  sowing_date: string;
  current_season_label: string | null;
  reported_stage: string | null;
  estimated_stage: string | null;
  harvested_quantity_base: string;
  harvested_base_kind: string | null;
  status: string;
  updates: Array<{ id: string; update_date: string; stage: string; notes: string | null; photo_media_ids: string[] }>;
  harvest_events: Array<{
    id: string;
    sequence_no: number;
    harvest_date: string;
    season_label: string | null;
    total_quantity: string;
    unit_code: string;
    is_final_harvest: boolean;
    voided_at: string | null;
    lots: Array<{ id: string; lot_code: string; actual_quantity: string; unit_code: string; grade: string | null; status: string }>;
  }>;
};

const STAGES = [
  "land_preparation",
  "sowing_transplanting",
  "germination",
  "vegetative",
  "flowering",
  "fruiting",
  "maturity",
  "harvesting",
];

export default function CropCycleDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [cycle, setCycle] = useState<CycleDetail | null>(null);
  const [units, setUnits] = useState<UnitRef[]>([]);

  const [stage, setStage] = useState("vegetative");
  const [notes, setNotes] = useState("");
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState<string | null>(null);
  const [uploadedMediaId, setUploadedMediaId] = useState<string | null>(null);
  const [progressError, setProgressError] = useState<string | null>(null);
  const [savingUpdate, setSavingUpdate] = useState(false);
  const photoInputRef = useRef<HTMLInputElement | null>(null);

  const [harvestDate, setHarvestDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [lotQty, setLotQty] = useState("");
  const [lotUnitId, setLotUnitId] = useState<number | "">("");
  const [lotGrade, setLotGrade] = useState("A");
  const [seasonLabel, setSeasonLabel] = useState("");
  const [isFinal, setIsFinal] = useState(false);

  const load = useCallback(async () => {
    try {
      const [c, u] = await Promise.all([api<CycleDetail>(`/crop-cycles/${id}`), api<UnitRef[]>("/ref/units")]);
      setCycle(c);
      const lotUnits = u.filter((x) => x.confirmed && (x.kind === "mass" || x.kind === "count"));
      setUnits(lotUnits);
      if (lotUnits.length > 0 && lotUnitId === "") {
        setLotUnitId((lotUnits.find((x) => x.code === "KG") ?? lotUnits[0]).id);
      }
      if (c.current_season_label && !seasonLabel) setSeasonLabel(c.current_season_label);
    } catch {
      toast.error("Could not load crop cycle.");
    }
  }, [id, lotUnitId, seasonLabel]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    return () => {
      if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    };
  }, [photoPreviewUrl]);

  function handlePhotoChange(e: React.ChangeEvent<HTMLInputElement>) {
    setProgressError(null);
    const file = e.target.files?.[0] ?? null;
    if (!file) return;
    const allowed = new Set(["image/jpeg", "image/jpg", "image/png"]);
    if (!allowed.has(file.type.toLowerCase())) {
      setProgressError("Please choose a JPG or PNG image.");
      e.target.value = "";
      return;
    }
    if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    setPhotoFile(file);
    setPhotoPreviewUrl(URL.createObjectURL(file));
    setUploadedMediaId(null);
  }

  function handleRemovePhoto() {
    if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    setPhotoFile(null);
    setPhotoPreviewUrl(null);
    setUploadedMediaId(null);
    setProgressError(null);
    if (photoInputRef.current) photoInputRef.current.value = "";
  }

  async function handleUpdate(e: React.FormEvent) {
    e.preventDefault();
    if (savingUpdate) return;
    setSavingUpdate(true);
    setProgressError(null);
    try {
      let mediaId = uploadedMediaId;
      if (photoFile && !mediaId) {
        const contentType = photoFile.type.toLowerCase() === "image/jpg" ? "image/jpeg" : photoFile.type.toLowerCase();
        const up = await api<{ media_id: string }>("/media/upload-url", {
          method: "POST",
          json: {
            purpose: "crop_photo",
            content_type: contentType,
            size_bytes: photoFile.size || 1,
          },
        });
        await api(`/media/${up.media_id}/upload`, {
          method: "PUT",
          body: photoFile,
        });
        await api(`/media/${up.media_id}/complete`, { method: "POST" });
        mediaId = up.media_id;
        setUploadedMediaId(mediaId);
      }

      await api(`/crop-cycles/${id}/updates`, {
        method: "POST",
        json: {
          stage,
          notes: notes || null,
          photo_media_ids: mediaId ? [mediaId] : [],
        },
      });
      toast.success("Progress update recorded.");
      setNotes("");
      handleRemovePhoto();
      await load();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to record update.";
      setProgressError(msg);
      toast.error(msg);
    } finally {
      setSavingUpdate(false);
    }
  }

  async function handleHarvest(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/crop-cycles/${id}/harvest-events`, {
        method: "POST",
        json: {
          harvest_date: harvestDate,
          season_label: cycle?.lifecycle_type === "perennial" ? seasonLabel : null,
          is_final_harvest: cycle?.lifecycle_type === "annual_single_harvest" ? true : isFinal,
          lots: [{ quantity: Number(lotQty), unit_id: Number(lotUnitId), grade: lotGrade || null }],
        },
      });
      toast.success("Harvest event recorded and produce lot created.");
      setLotQty("");
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to record harvest.");
    }
  }

  async function handleTransition(action: string) {
    try {
      await api(`/crop-cycles/${id}/status`, { method: "POST", json: { action } });
      toast.success("Cycle status updated.");
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Action not allowed.");
    }
  }

  if (!cycle) return <p className="text-sm text-charcoal-600">Loading crop cycle...</p>;

  return (
    <>
      <PageHeader
        eyebrow={`${cycle.farm_name} · ${cycle.plot_name} · ${cycle.lifecycle_type.replace(/_/g, " ")}`}
        title={`${cycle.crop_name}${cycle.current_season_label ? ` (${cycle.current_season_label})` : ""}`}
        actions={
          <div className="flex flex-wrap gap-2">
            <Badge tone="success">{cycle.status.replace(/_/g, " ")}</Badge>
            {cycle.lifecycle_type === "annual_multi_harvest" && (cycle.status === "active" || cycle.status === "in_harvest") && (
              <Button size="sm" variant="secondary" onClick={() => handleTransition("close")}>
                Close cycle
              </Button>
            )}
            {cycle.lifecycle_type === "perennial" && (cycle.status === "active" || cycle.status === "in_production") && (
              <Button size="sm" variant="secondary" onClick={() => handleTransition("retire")}>
                Retire planting
              </Button>
            )}
          </div>
        }
      />

      <HarvestWindowPlanner cycle={cycle} reload={load} />

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardTitle>Record progress update</CardTitle>
          <form onSubmit={handleUpdate} className="mt-4 grid gap-3">
            <div>
              <Label>Growth stage</Label>
              <select
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={stage}
                onChange={(e) => setStage(e.target.value)}
              >
                {STAGES.map((s) => (
                  <option key={s} value={s}>
                    {s.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label htmlFor="progress-notes">Notes</Label>
              <Input
                id="progress-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Observations, field condition..."
              />
            </div>
            <div>
              <Label htmlFor="progress-photo">Photo (optional, JPG or PNG)</Label>
              <input
                ref={photoInputRef}
                id="progress-photo"
                type="file"
                accept="image/jpeg,image/png,.jpg,.jpeg,.png"
                onChange={handlePhotoChange}
                disabled={savingUpdate}
                className="mt-1 block w-full text-sm text-charcoal-700 file:mr-3 file:rounded-lg file:border file:border-border-strong file:bg-sand-50 file:px-3 file:py-2 file:text-sm file:font-medium"
              />
              {photoPreviewUrl && photoFile && (
                <div className="mt-3 flex items-center gap-3 rounded-xl border border-border-subtle bg-sand-50 p-2.5">
                  <img
                    src={photoPreviewUrl}
                    alt="Selected crop progress photo"
                    className="h-16 w-16 rounded-lg object-cover"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium text-charcoal-900">{photoFile.name}</p>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      className="mt-1.5"
                      onClick={handleRemovePhoto}
                      disabled={savingUpdate}
                    >
                      Remove photo
                    </Button>
                  </div>
                </div>
              )}
            </div>
            {progressError && (
              <p role="alert" className="text-sm font-medium text-terracotta-700">
                {progressError}
              </p>
            )}
            <Button type="submit" className="self-start" disabled={savingUpdate}>
              {savingUpdate ? "Saving..." : "Add update"}
            </Button>
          </form>

          <div className="mt-5 divide-y divide-border-subtle">
            {cycle.updates.map((u) => (
              <div key={u.id} className="py-3 text-sm">
                <div className="flex justify-between gap-2">
                  <span className="font-medium">{u.stage.replace(/_/g, " ")}</span>
                  <span className="text-charcoal-500">{u.update_date}</span>
                </div>
                {u.notes && <p className="mt-1 text-charcoal-600">{u.notes}</p>}
                {u.photo_media_ids?.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-2">
                    {u.photo_media_ids.map((mid) => (
                      <a
                        key={mid}
                        href={`/api/v1/media/${mid}/content`}
                        target="_blank"
                        rel="noreferrer"
                        className="block overflow-hidden rounded-lg border border-border-subtle"
                      >
                        <img
                          src={`/api/v1/media/${mid}/content`}
                          alt={`Crop progress on ${u.update_date}`}
                          className="h-28 w-28 object-cover sm:h-32 sm:w-32"
                        />
                      </a>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardTitle>Record harvest event & produce lot</CardTitle>
          <form onSubmit={handleHarvest} className="mt-4 grid gap-3 sm:grid-cols-2">
            <div>
              <Label>Harvest date</Label>
              <Input type="date" value={harvestDate} onChange={(e) => setHarvestDate(e.target.value)} required />
            </div>
            {cycle.lifecycle_type === "perennial" && (
              <div>
                <Label>Season label</Label>
                <Input value={seasonLabel} onChange={(e) => setSeasonLabel(e.target.value)} required placeholder="2026-27" />
              </div>
            )}
            <div>
              <Label>Quantity</Label>
              <Input type="number" step="0.001" min="0.001" value={lotQty} onChange={(e) => setLotQty(e.target.value)} required />
            </div>
            <div>
              <Label>Unit</Label>
              <select
                className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={lotUnitId}
                onChange={(e) => setLotUnitId(Number(e.target.value))}
              >
                {units.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label>Grade</Label>
              <Input value={lotGrade} onChange={(e) => setLotGrade(e.target.value)} placeholder="A" />
            </div>
            {cycle.lifecycle_type === "annual_multi_harvest" && (
              <label className="flex items-center gap-2 self-end pb-2 text-sm">
                <input type="checkbox" checked={isFinal} onChange={(e) => setIsFinal(e.target.checked)} />
                Final harvest (completes cycle)
              </label>
            )}
            <div className="sm:col-span-2">
              <Button type="submit">Record harvest</Button>
            </div>
          </form>

          <div className="mt-5 divide-y divide-border-subtle">
            {cycle.harvest_events.map((ev) => (
              <div key={ev.id} className="py-3 text-sm">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">
                    Harvest #{ev.sequence_no} · {ev.total_quantity} {ev.unit_code}
                  </span>
                  <span className="text-charcoal-500">{ev.harvest_date}</span>
                </div>
                <div className="mt-1 flex flex-wrap gap-2">
                  {ev.lots.map((l) => (
                    <Badge key={l.id} tone={ev.voided_at ? "danger" : "neutral"}>
                      {l.lot_code}: {l.actual_quantity} {l.unit_code} {l.grade ? `(${l.grade})` : ""}
                    </Badge>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </>
  );
}
