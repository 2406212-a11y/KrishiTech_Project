"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";

type ReqItem = {
  id: string;
  crop_name: string;
  quantity: string;
  unit_code: string;
  period_start: string;
  period_end: string;
  status: string;
};
type MatchItem = {
  id: string;
  overall_score: string;
  factors: Array<{ factor: string; status: string; explanation: string }>;
  availability: { location_label: string; quantity_estimate: string; unit_code: string } | null;
};

export default function BuyerRequirementsPage() {
  const [reqs, setReqs] = useState<ReqItem[]>([]);
  const [crops, setCrops] = useState<Array<{ id: number; name: string }>>([]);
  const [units, setUnits] = useState<Array<{ id: number; code: string; kind: string; confirmed: boolean }>>([]);
  const [matches, setMatches] = useState<Record<string, MatchItem[]>>({});

  const [cropId, setCropId] = useState<number | "">("");
  const [unitId, setUnitId] = useState<number | "">("");
  const [qty, setQty] = useState("500");
  const [start, setStart] = useState(() => new Date().toISOString().slice(0, 10));
  const [end, setEnd] = useState(() => new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10));

  const load = useCallback(async () => {
    try {
      const [r, c, u] = await Promise.all([
        api<ReqItem[]>("/requirements"),
        api<Array<{ id: number; name: string }>>("/ref/crops"),
        api<Array<{ id: number; code: string; kind: string; confirmed: boolean }>>("/ref/units"),
      ]);
      setReqs(r);
      setCrops(c);
      const tradeUnits = u.filter((x) => x.confirmed && (x.kind === "mass" || x.kind === "count"));
      setUnits(tradeUnits);
      if (c.length > 0 && cropId === "") setCropId(c[0].id);
      if (tradeUnits.length > 0 && unitId === "") setUnitId((tradeUnits.find((x) => x.code === "KG") ?? tradeUnits[0]).id);
    } catch {
      toast.error("Could not load requirements.");
    }
  }, [cropId, unitId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api("/requirements", {
        method: "POST",
        json: {
          crop_id: Number(cropId),
          quantity: Number(qty),
          unit_id: Number(unitId),
          period_start: start,
          period_end: end,
          open_immediately: true,
        },
      });
      toast.success("Requirement published.");
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not create requirement.");
    }
  }

  async function viewMatches(reqId: string) {
    try {
      const m = await api<MatchItem[]>(`/requirements/${reqId}/matches`);
      setMatches((prev) => ({ ...prev, [reqId]: m }));
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Verification required to view matches.");
    }
  }

  return (
    <>
      <PageHeader title="Procurement requirements" eyebrow="Buyer demand" />
      <Card>
        <CardTitle>Create requirement</CardTitle>
        <form onSubmit={handleCreate} className="mt-3 grid gap-3 sm:grid-cols-5">
          <div>
            <Label>Crop</Label>
            <select className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm" value={cropId} onChange={(e) => setCropId(Number(e.target.value))}>
              {crops.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div>
            <Label>Quantity</Label>
            <Input type="number" step="0.01" min="1" value={qty} onChange={(e) => setQty(e.target.value)} required />
          </div>
          <div>
            <Label>Unit</Label>
            <select className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm" value={unitId} onChange={(e) => setUnitId(Number(e.target.value))}>
              {units.map((u) => <option key={u.id} value={u.id}>{u.code}</option>)}
            </select>
          </div>
          <div>
            <Label>From</Label>
            <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
          </div>
          <div>
            <Label>To</Label>
            <Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} required />
          </div>
          <div className="sm:col-span-5">
            <Button type="submit">Publish requirement</Button>
          </div>
        </form>
      </Card>

      <div className="grid gap-4">
        {reqs.map((r) => (
          <Card key={r.id}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>{r.crop_name} · {r.quantity} {r.unit_code}</CardTitle>
                <p className="text-sm text-charcoal-600">{r.period_start} to {r.period_end}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone="success">{r.status}</Badge>
                <Button size="sm" variant="secondary" onClick={() => viewMatches(r.id)}>View matches</Button>
              </div>
            </div>
            {matches[r.id] && (
              <div className="mt-3 space-y-2 border-t border-border-subtle pt-3">
                {matches[r.id].length === 0 ? (
                  <p className="text-sm text-charcoal-500">No matches found yet.</p>
                ) : (
                  matches[r.id].map((m) => (
                    <div key={m.id} className="rounded-lg bg-cream-50 p-3 text-sm">
                      <div className="flex justify-between font-semibold">
                        <span>{m.availability?.location_label} · Est. {m.availability?.quantity_estimate} {m.availability?.unit_code}</span>
                        <Badge tone="success">Score {Math.round(Number(m.overall_score) * 100)}%</Badge>
                      </div>
                      <ul className="mt-1 text-xs text-charcoal-600">
                        {m.factors.map((f) => <li key={f.factor}>• {f.factor}: {f.explanation}</li>)}
                      </ul>
                    </div>
                  ))
                )}
              </div>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
