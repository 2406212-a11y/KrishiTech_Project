"use client";

import { useCallback, useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";

import { SimulatedBadge } from "@/components/kt/data-badges";
import { PageHeader } from "@/components/kt/page-header";
import { EmptyState } from "@/components/kt/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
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

type MarketRef = { id: number; name: string; state_id: number; district_id: number | null };
type CommodityRef = { id: number; name: string };

function formatPrice(modal: string | null, unitCode: string): string {
  if (modal === null) return "—";
  const formatted = Number(modal).toLocaleString("en-IN", { maximumFractionDigits: 2 });
  const unit = unitCode === "QUINTAL" ? "quintal" : unitCode;
  return `₹${formatted}/${unit}`;
}

function formatDate(isoDate: string): string {
  const parsed = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return isoDate;
  return parsed.toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
}

export function MandiPricesView({ title, eyebrow }: { title: string; eyebrow: string }) {
  const [markets, setMarkets] = useState<MarketRef[]>([]);
  const [commodities, setCommodities] = useState<CommodityRef[]>([]);
  const [marketId, setMarketId] = useState<string>("");
  const [commodityId, setCommodityId] = useState<string>("");
  const [prices, setPrices] = useState<PriceObs[]>([]);
  const [series, setSeries] = useState<PriceObs[]>([]);

  useEffect(() => {
    Promise.all([api<MarketRef[]>("/ref/markets"), api<CommodityRef[]>("/ref/commodities")])
      .then(([mkts, comms]) => {
        setMarkets(mkts);
        setCommodities(comms);
      })
      .catch(() => toast.error("Could not load market filters."));
  }, []);

  const load = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (marketId) qs.set("market", marketId);
      if (commodityId) qs.set("commodity", commodityId);
      const query = qs.toString() ? `?${qs.toString()}` : "";
      const obs = await api<PriceObs[]>(`/prices/latest${query}`);
      setPrices(obs);
      const targetCommodity = commodityId || (obs[0] ? String(obs[0].commodity_id) : "");
      const targetMarket = marketId || (obs[0] ? String(obs[0].market_id) : "");
      if (targetCommodity && targetMarket) {
        const s = await api<PriceObs[]>(`/prices/series?commodity=${targetCommodity}&market=${targetMarket}`);
        setSeries(s);
      } else {
        setSeries([]);
      }
    } catch {
      toast.error("Could not load market prices.");
    }
  }, [marketId, commodityId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <>
      <PageHeader title={title} eyebrow={eyebrow} />
      <Card className="mb-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <Label htmlFor="mandi-market">Market</Label>
            <select
              id="mandi-market"
              className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
              value={marketId}
              onChange={(e) => setMarketId(e.target.value)}
            >
              <option value="">All markets</option>
              {markets.map((m) => (
                <option key={m.id} value={String(m.id)}>
                  {m.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <Label htmlFor="mandi-commodity">Commodity</Label>
            <select
              id="mandi-commodity"
              className="h-11 w-full rounded-[10px] border border-border-strong bg-white px-3 text-sm"
              value={commodityId}
              onChange={(e) => setCommodityId(e.target.value)}
            >
              <option value="">All commodities</option>
              {commodities.map((c) => (
                <option key={c.id} value={String(c.id)}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Card>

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
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle>
                  {series[0].commodity_name} — {series[0].market_name} ({series[0].unit_code})
                </CardTitle>
                <span className="text-xs text-charcoal-600">{series.length} historical observations</span>
              </div>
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
                      Reported {formatDate(p.reported_date)} · Source: {p.source_name}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {p.is_simulated && <SimulatedBadge />}
                    {p.quality_flags > 0 && <Badge tone="warning">Flagged ({p.quality_flags})</Badge>}
                    <span className="font-semibold text-forest-700">
                      {formatPrice(p.modal_price, p.unit_code)}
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
