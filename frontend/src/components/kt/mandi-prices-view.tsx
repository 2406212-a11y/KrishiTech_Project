"use client";

import { useCallback, useEffect, useRef, useState } from "react";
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
type ForecastCardData = {
  available: boolean;
  status: string;
  reason: string | null;
  forecast_date: string;
  latest_reported_date: string | null;
  latest_reported_price: string | null;
  unit_code: string;
  horizons: Array<{
    horizon_days: number;
    target_date: string;
    estimated_price: string;
    typical_backtest_error: string | null;
    held_out_scored: number;
    baseline_mae: string | null;
  }>;
};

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
  const [forecast, setForecast] = useState<ForecastCardData | null>(null);
  const [loadingPrices, setLoadingPrices] = useState<boolean>(true);
  const [loadingForecast, setLoadingForecast] = useState<boolean>(false);
  const [pricesError, setPricesError] = useState<string | null>(null);
  const requestIdRef = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<MarketRef[]>("/ref/markets", { signal: controller.signal }),
      api<CommodityRef[]>("/ref/commodities", { signal: controller.signal }),
    ])
      .then(([mkts, comms]) => {
        if (controller.signal.aborted) return;
        setMarkets(mkts);
        setCommodities(comms);
      })
      .catch(() => {
        if (!controller.signal.aborted) toast.error("Could not load market filters.");
      });
    return () => controller.abort();
  }, []);

  const load = useCallback(
    async (signal: AbortSignal) => {
      const seq = ++requestIdRef.current;
      const isStale = () => signal.aborted || requestIdRef.current !== seq;

      setPrices([]);
      setSeries([]);
      setForecast(null);
      setPricesError(null);
      setLoadingPrices(true);
      setLoadingForecast(false);

      try {
        const qs = new URLSearchParams();
        if (marketId) qs.set("market", marketId);
        if (commodityId) qs.set("commodity", commodityId);
        const query = qs.toString() ? `?${qs.toString()}` : "";
        const obs = await api<PriceObs[]>(`/prices/latest${query}`, { signal });
        if (isStale()) return;
        setPrices(obs);
        setLoadingPrices(false);

        const targetCommodity = commodityId || (obs[0] ? String(obs[0].commodity_id) : "");
        const targetMarket = marketId || (obs[0] ? String(obs[0].market_id) : "");
        if (!targetCommodity || !targetMarket) {
          return;
        }

        void api<PriceObs[]>(`/prices/series?commodity=${targetCommodity}&market=${targetMarket}`, { signal })
          .then((s) => {
            if (!isStale()) setSeries(s);
          })
          .catch(() => {
            if (!isStale()) {
              setSeries([]);
              toast.error("Could not load historical price chart.");
            }
          });

        setLoadingForecast(true);
        void api<ForecastCardData>(
          `/prices/forecast-card?commodity=${targetCommodity}&market=${targetMarket}`,
          { signal },
        )
          .then((fc) => {
            if (!isStale()) {
              setForecast(fc);
              setLoadingForecast(false);
            }
          })
          .catch(() => {
            if (!isStale()) {
              setForecast({
                available: false,
                status: "unavailable",
                reason: "Forecast unavailable right now.",
                forecast_date: "",
                latest_reported_date: null,
                latest_reported_price: null,
                unit_code: "QUINTAL",
                horizons: [],
              });
              setLoadingForecast(false);
            }
          });
      } catch {
        if (!isStale()) {
          setPrices([]);
          setSeries([]);
          setForecast(null);
          setLoadingPrices(false);
          setLoadingForecast(false);
          setPricesError("Could not load market prices.");
          toast.error("Could not load market prices.");
        }
      }
    },
    [marketId, commodityId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  function handleMarketChange(nextMarket: string) {
    setPrices([]);
    setSeries([]);
    setForecast(null);
    setPricesError(null);
    setLoadingPrices(true);
    setMarketId(nextMarket);
  }

  function handleCommodityChange(nextCommodity: string) {
    setPrices([]);
    setSeries([]);
    setForecast(null);
    setPricesError(null);
    setLoadingPrices(true);
    setCommodityId(nextCommodity);
  }

  const forecastCard = (loadingForecast || forecast) && (
    <Card className={prices.length === 0 ? "mb-5" : undefined}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <CardTitle>7-day price forecast</CardTitle>
        <Badge tone={forecast?.available ? "success" : "neutral"}>
          {loadingForecast
            ? "Loading"
            : forecast?.available
              ? "Simple Exponential Smoothing"
              : "Unavailable"}
        </Badge>
      </div>
      {loadingForecast ? (
        <p className="mt-2 text-sm text-charcoal-600">Loading 7-day forecast...</p>
      ) : (
        forecast && (
          <>
            {forecast.latest_reported_price && forecast.latest_reported_date && (
              <p className="mt-2 text-sm text-charcoal-700">
                Latest reported price:{" "}
                <strong className="text-charcoal-900">
                  {formatPrice(forecast.latest_reported_price, forecast.unit_code)}
                </strong>{" "}
                on {formatDate(forecast.latest_reported_date)}
              </p>
            )}
            {forecast.available ? (
              <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {forecast.horizons.map((h) => (
                  <div key={h.horizon_days} className="rounded-lg border border-border-subtle p-3 text-sm">
                    <p className="text-xs text-charcoal-600">
                      +{h.horizon_days}d · {formatDate(h.target_date)}
                    </p>
                    <p className="mt-1 font-semibold text-forest-700">
                      Estimated: {formatPrice(h.estimated_price, forecast.unit_code)}
                    </p>
                    {h.typical_backtest_error && (
                      <p className="mt-1 text-xs text-charcoal-500">
                        Typical backtest error: {formatPrice(h.typical_backtest_error, forecast.unit_code)}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-sm text-charcoal-700">{forecast.reason}</p>
            )}
          </>
        )
      )}
    </Card>
  );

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
              onChange={(e) => handleMarketChange(e.target.value)}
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
              onChange={(e) => handleCommodityChange(e.target.value)}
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

      {prices.length === 0 && forecastCard}

      {loadingPrices ? (
        <Card>
          <p className="text-sm text-charcoal-600">Loading market prices...</p>
        </Card>
      ) : pricesError ? (
        <Card>
          <p role="alert" className="text-sm text-danger-700">
            {pricesError}
          </p>
        </Card>
      ) : prices.length === 0 ? (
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
          {forecastCard}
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
