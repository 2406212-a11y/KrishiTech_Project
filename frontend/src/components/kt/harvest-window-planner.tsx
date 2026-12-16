"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";

export type HarvestSuggestion = {
  available: boolean;
  window_start: string | null;
  window_end: string | null;
  transplanting_date: string | null;
  matched_variety: string | null;
  matched_season: string | null;
  matched_location: string | null;
  days_min: number | null;
  days_max: number | null;
  source_label: string | null;
  source_url: string | null;
  note: string | null;
  reason_unavailable: string | null;
};

export type SavedEstimate = {
  id: string;
  window_start: string;
  window_end: string;
  quantity_low: string | null;
  quantity_high: string | null;
  unit_id: number | null;
  method: string;
};

export type PlannerCycle = {
  id: string;
  crop_name: string;
  district_name: string;
  state_name: string;
  variety_text: string | null;
  variety_name: string | null;
  season: string;
  sowing_date: string;
  transplanting_date: string | null;
  current_estimate: SavedEstimate | null;
  harvest_suggestion: HarvestSuggestion;
};

const SEASONS = ["kharif", "rabi", "summer", "perennial", "other"] as const;

export function HarvestWindowPlanner({
  cycle,
  reload,
}: {
  cycle: PlannerCycle;
  reload: () => Promise<void>;
}) {
  const effectiveVariety = cycle.variety_name ?? cycle.variety_text ?? "";
  const [variety, setVariety] = useState(effectiveVariety);
  const [season, setSeason] = useState(cycle.season);
  const [transplantingDate, setTransplantingDate] = useState(cycle.transplanting_date ?? "");
  const [plantingError, setPlantingError] = useState<string | null>(null);
  const [savingPlanting, setSavingPlanting] = useState(false);

  const [windowStart, setWindowStart] = useState(cycle.current_estimate?.window_start ?? "");
  const [windowEnd, setWindowEnd] = useState(cycle.current_estimate?.window_end ?? "");
  const [usedSuggestion, setUsedSuggestion] = useState(false);
  const [savingEstimate, setSavingEstimate] = useState(false);

  useEffect(() => {
    setVariety(effectiveVariety);
    setSeason(cycle.season);
    setTransplantingDate(cycle.transplanting_date ?? "");
  }, [cycle.id, effectiveVariety, cycle.season, cycle.transplanting_date]);

  useEffect(() => {
    if (cycle.current_estimate) {
      setWindowStart(cycle.current_estimate.window_start);
      setWindowEnd(cycle.current_estimate.window_end);
    }
  }, [cycle.current_estimate]);

  async function savePlanting(e: React.FormEvent) {
    e.preventDefault();
    setPlantingError(null);
    setSavingPlanting(true);
    const payload: Record<string, string | null> = {
      season,
      transplanting_date: transplantingDate || null,
    };
    if (variety.trim() !== effectiveVariety.trim()) {
      payload.variety_text = variety.trim() || null;
    }
    try {
      await api(`/crop-cycles/${cycle.id}`, {
        method: "PATCH",
        json: payload,
      });
      toast.success("Planting details saved.");
      await reload();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Could not save planting details.";
      setPlantingError(msg);
      toast.error(msg);
    } finally {
      setSavingPlanting(false);
    }
  }

  function applySuggestion() {
    if (!cycle.harvest_suggestion.available || !cycle.harvest_suggestion.window_start || !cycle.harvest_suggestion.window_end) {
      return;
    }
    setWindowStart(cycle.harvest_suggestion.window_start);
    setWindowEnd(cycle.harvest_suggestion.window_end);
    setUsedSuggestion(true);
    toast.success("Suggested dates copied to your estimate form. Review and tap Save estimate.");
  }

  async function saveEstimate(e: React.FormEvent) {
    e.preventDefault();
    setSavingEstimate(true);
    try {
      await api(`/crop-cycles/${cycle.id}/harvest-estimates`, {
        method: "POST",
        json: {
          window_start: windowStart,
          window_end: windowEnd,
          used_suggestion: usedSuggestion,
          ...(cycle.current_estimate?.quantity_low != null
            ? { quantity_low: cycle.current_estimate.quantity_low }
            : {}),
          ...(cycle.current_estimate?.quantity_high != null
            ? { quantity_high: cycle.current_estimate.quantity_high }
            : {}),
          ...(cycle.current_estimate?.unit_id != null
            ? { unit_id: cycle.current_estimate.unit_id }
            : {}),
        },
      });
      toast.success("Harvest estimate saved.");
      setUsedSuggestion(false);
      await reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not save harvest estimate.");
    } finally {
      setSavingEstimate(false);
    }
  }

  const s = cycle.harvest_suggestion;

  return (
    <Card className="mb-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <CardTitle>Harvest window planning</CardTitle>
        <Badge tone="neutral">
          {[cycle.district_name, cycle.state_name].filter(Boolean).join(", ") || "Plot location"}
        </Badge>
      </div>
      <p className="mt-1 text-sm text-charcoal-600">
        Enter your planting details to check for a sourced harvest-window suggestion, then confirm or edit your own estimate below.
      </p>

      <div className="mt-4 grid gap-5 lg:grid-cols-2">
        <form onSubmit={savePlanting} className="grid gap-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <Label htmlFor="planting-variety">Variety</Label>
              <Input
                id="planting-variety"
                value={variety}
                onChange={(e) => setVariety(e.target.value)}
                placeholder="e.g. Bhima Shubhra"
                maxLength={120}
              />
            </div>
            <div>
              <Label htmlFor="planting-season">Season</Label>
              <select
                id="planting-season"
                className="h-12 w-full rounded-[12px] border border-[#c9cfc6] bg-surface px-3.5 text-base text-charcoal-900"
                value={season}
                onChange={(e) => setSeason(e.target.value)}
              >
                {SEASONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <Label htmlFor="transplanting-date">Transplanting date</Label>
            <Input
              id="transplanting-date"
              type="date"
              value={transplantingDate}
              onChange={(e) => {
                setTransplantingDate(e.target.value);
                setPlantingError(null);
              }}
            />
            <p className="mt-1 text-xs text-charcoal-500">
              Sowing date on record: {cycle.sowing_date} (kept separate from transplanting).
            </p>
          </div>
          {plantingError && (
            <p role="alert" className="text-sm text-danger-700">
              {plantingError}
            </p>
          )}
          <Button type="submit" variant="secondary" className="w-full sm:w-fit" disabled={savingPlanting}>
            Save planting info
          </Button>
        </form>

        <div className="grid gap-3">
          <div className="rounded-lg border border-border-subtle bg-cream-50 p-3.5 text-sm">
            {s.available ? (
              <div className="grid gap-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-semibold text-charcoal-900">Suggested harvest window</p>
                  <Badge tone="success">
                    {s.days_min}–{s.days_max} days
                  </Badge>
                </div>
                <p className="text-base font-semibold text-forest-800">
                  {s.window_start} to {s.window_end}
                </p>
                <p className="text-charcoal-700">
                  Based on transplanting {s.transplanting_date} · {s.matched_variety} · {s.matched_season} · {s.matched_location}
                </p>
                {s.note && <p className="text-xs text-charcoal-600">{s.note}</p>}
                {s.source_url && (
                  <a
                    href={s.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs font-medium text-forest-700 underline"
                  >
                    Source: {s.source_label ?? s.source_url}
                  </a>
                )}
                <Button type="button" variant="secondary" className="mt-1 w-full sm:w-fit" onClick={applySuggestion}>
                  Use suggested dates
                </Button>
              </div>
            ) : (
              <div className="grid gap-1">
                <p className="font-semibold text-charcoal-900">No suggestion available</p>
                <p className="text-charcoal-600">
                  {s.reason_unavailable ?? "No reviewed rule matches this crop cycle. You can still enter your harvest window manually."}
                </p>
              </div>
            )}
          </div>

          <form onSubmit={saveEstimate} className="grid gap-3 rounded-lg border border-border-subtle p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-semibold text-charcoal-900">Your saved harvest estimate</p>
              {cycle.current_estimate && (
                <span className="text-xs text-charcoal-600">
                  Saved: {cycle.current_estimate.window_start} to {cycle.current_estimate.window_end}
                </span>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="estimate-start">Harvest window start</Label>
                <Input
                  id="estimate-start"
                  type="date"
                  value={windowStart}
                  onChange={(e) => {
                    setWindowStart(e.target.value);
                    setUsedSuggestion(false);
                  }}
                  required
                />
              </div>
              <div>
                <Label htmlFor="estimate-end">Harvest window end</Label>
                <Input
                  id="estimate-end"
                  type="date"
                  value={windowEnd}
                  onChange={(e) => {
                    setWindowEnd(e.target.value);
                    setUsedSuggestion(false);
                  }}
                  required
                />
              </div>
            </div>
            <p className="text-xs text-charcoal-500">
              This is an estimate that still needs field confirmation. Saving it does not change published availability, agreed order dates, or actual harvests.
            </p>
            <Button type="submit" className="w-full sm:w-fit" disabled={savingEstimate}>
              Save estimate
            </Button>
          </form>
        </div>
      </div>
    </Card>
  );
}
