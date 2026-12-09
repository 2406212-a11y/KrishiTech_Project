"use client";

import { useCallback, useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";

import { SimulatedBadge } from "@/components/kt/data-badges";
import { PageHeader } from "@/components/kt/page-header";
import { EmptyState } from "@/components/kt/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";

type PriceObs = {
  id: number;
  market_id: number;
  market_name: string;
  state_name: string;
  commodity_id: number;
  commodity_name: string;
  variety_name: string;
  unit_code: string;
  reported_date: string;
  min_price: string | null;
  max_price: string | null;
  modal_price: string | null;
  quality_flags: number;
  source_name: string;
  is_simulated: boolean;
};

export function MandiPricesView({ title, eyebrow }: { title: string; eyebrow: string }) {
  const [prices, setPrices] = useState<PriceObs[]>([]);
  const [series, setSeries] = useState<PriceObs[]>([]);

  const load = useCallback(async () => {
    try {
      const obs = await api<PriceObs[]>("/prices/latest");
      setPrices(obs);
      if (obs.length > 0) {
        const s = await api<PriceObs[]>(`/prices/series?commodity=${obs[0].commodity_id}&market=${obs[0].market_id}`);
        setSeries(s);
      }
    } catch {
      toast.error("Could not load market prices.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <>
      <PageHeader title={title} eyebrow={eyebrow} />
      {prices.length === 0 ? (
        <Card>
          <EmptyState
            title="No reported mandi prices yet"
            body="Historical AGMARKNET imports and daily reported prices appear here with their market, reported date, unit, and source."
          />
        </Card>
      ) : (
        <div className="grid gap-5">
          {series.length > 1 && (
            <Card>
              <CardTitle>
                {series[0].commodity_name} — {series[0].market_name} ({series[0].unit_code})
              </CardTitle>
              <div className="mt-4 h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={series.map((p) => ({ date: p.reported_date, modal: Number(p.modal_price ?? 0) }))}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="modal" stroke="#2d6a4f" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          )}
          <Card>
            <CardTitle>Latest reported prices</CardTitle>
            <div className="mt-3 divide-y divide-border-subtle">
              {prices.map((p) => (
                <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                  <div>
                    <p className="font-semibold text-charcoal-900">
                      {p.commodity_name} ({p.variety_name}) — {p.market_name}, {p.state_name}
                    </p>
                    <p className="text-xs text-charcoal-600">
                      Reported {p.reported_date} · Source: {p.source_name}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {p.is_simulated && <SimulatedBadge />}
                    {p.quality_flags > 0 && <Badge tone="warning">Flagged ({p.quality_flags})</Badge>}
                    <span className="font-semibold text-forest-700">
                      INR {p.modal_price ?? "—"} / {p.unit_code}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
