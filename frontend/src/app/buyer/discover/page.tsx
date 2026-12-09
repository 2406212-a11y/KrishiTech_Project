"use client";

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

type Avail = {
  id: string;
  crop_id: number;
  crop_name: string;
  farmer_name: string | null;
  expected_from: string;
  expected_to: string;
  quantity_estimate: string;
  quantity_unit_id: number;
  unit_code: string;
  grade: string | null;
  location_label: string;
  expected_price_per_unit: string | null;
};

export default function BuyerDiscoverPage() {
  const [items, setItems] = useState<Avail[]>([]);
  const [offerTarget, setOfferTarget] = useState<Avail | null>(null);
  const [qty, setQty] = useState("");
  const [price, setPrice] = useState("");

  const load = useCallback(async () => {
    try {
      setItems(await api<Avail[]>("/discover/availability"));
    } catch {
      toast.error("Could not load available crops.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function sendOffer(e: React.FormEvent) {
    e.preventDefault();
    if (!offerTarget) return;
    try {
      await api("/offers", {
        method: "POST",
        json: {
          availability_id: offerTarget.id,
          crop_id: offerTarget.crop_id,
          quantity: Number(qty),
          unit_id: offerTarget.quantity_unit_id,
          price_per_unit: Number(price),
          price_unit_id: offerTarget.quantity_unit_id,
          delivery_from: offerTarget.expected_from,
          delivery_to: offerTarget.expected_to,
        },
      });
      toast.success("Offer sent to farmer.");
      setOfferTarget(null);
      setQty("");
      setPrice("");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not send offer.");
    }
  }

  return (
    <>
      <PageHeader title="Discover upcoming crops" eyebrow="Published availability" />
      {offerTarget && (
        <Card>
          <CardTitle>Make offer for {offerTarget.crop_name}</CardTitle>
          <form onSubmit={sendOffer} className="mt-3 flex flex-wrap items-end gap-3">
            <div>
              <Label>Quantity ({offerTarget.unit_code})</Label>
              <Input type="number" step="0.01" min="0.01" value={qty} onChange={(e) => setQty(e.target.value)} required />
            </div>
            <div>
              <Label>Price per {offerTarget.unit_code} (INR)</Label>
              <Input type="number" step="0.01" min="0.01" value={price} onChange={(e) => setPrice(e.target.value)} required />
            </div>
            <Button type="submit">Send offer</Button>
            <Button type="button" variant="ghost" onClick={() => setOfferTarget(null)}>
              Cancel
            </Button>
          </form>
        </Card>
      )}
      {items.length === 0 ? (
        <Card>
          <EmptyState title="No published supply yet" body="Farmer crop availabilities will appear here as they are published." />
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((a) => (
            <Card key={a.id}>
              <div className="flex items-center justify-between">
                <Badge tone="success">{a.location_label}</Badge>
                {a.grade && <Badge tone="neutral">Grade {a.grade}</Badge>}
              </div>
              <CardTitle className="mt-2">{a.crop_name}</CardTitle>
              <p className="mt-1 text-sm text-charcoal-600">
                Est. {a.quantity_estimate} {a.unit_code} · {a.expected_from} to {a.expected_to}
              </p>
              {a.farmer_name && <p className="text-xs text-charcoal-500">Farmer: {a.farmer_name}</p>}
              <Button size="sm" className="mt-3" onClick={() => setOfferTarget(a)}>
                Make offer
              </Button>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
