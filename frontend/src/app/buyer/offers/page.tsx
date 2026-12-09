"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";

type OfferItem = {
  id: string;
  farmer_name: string;
  crop_name: string;
  quantity: string;
  unit_code: string;
  price_per_unit: string;
  status: string;
  awaiting_party: string | null;
  current_round: number;
};

export default function BuyerOffersPage() {
  const [offers, setOffers] = useState<OfferItem[]>([]);
  const load = useCallback(() => {
    api<OfferItem[]>("/offers").then(setOffers).catch(() => toast.error("Could not load offers."));
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  async function act(id: string, action: "accept" | "reject" | "withdraw") {
    try {
      await api(`/offers/${id}/${action}`, { method: "POST" });
      toast.success(`Offer ${action}ed.`);
      load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Action failed.");
    }
  }

  return (
    <>
      <PageHeader title="Enquiries & offers" eyebrow="Negotiations" />
      <div className="grid gap-4">
        {offers.map((o) => (
          <Card key={o.id}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>{o.crop_name} · {o.quantity} {o.unit_code} @ INR {o.price_per_unit}</CardTitle>
                <p className="text-sm text-charcoal-600">Farmer: {o.farmer_name} · Round {o.current_round}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone="neutral">{o.status}</Badge>
                {o.awaiting_party === "buyer" && (
                  <>
                    <Button size="sm" onClick={() => act(o.id, "accept")}>Accept</Button>
                    <Button size="sm" variant="secondary" onClick={() => act(o.id, "reject")}>Reject</Button>
                  </>
                )}
              </div>
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}
