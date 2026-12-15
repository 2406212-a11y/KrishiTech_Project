"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";

type Terms = {
  quantity: string;
  unit_id: number;
  unit_code: string;
  price_per_unit: string;
  price_unit_id: number;
  price_unit_code: string;
  delivery_from: string;
  delivery_to: string;
  delivery_terms: string | null;
  quality_terms: string | null;
};

export type OfferTermsData = Terms & {
  id: string;
  current_round: number;
  order_id: string | null;
  counter_offers: (Terms & { round_no: number })[];
};

export function latestTerms(offer: OfferTermsData) {
  return offer.counter_offers.find((counter) => counter.round_no === offer.current_round) ?? offer;
}

export function OfferTerms({ offer, canRespond, reload }: {
  offer: OfferTermsData;
  canRespond: boolean;
  reload: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const terms = latestTerms(offer);

  return (
    <div className="mt-3 grid gap-2 text-sm">
      <p>Pickup or delivery: {terms.delivery_from} to {terms.delivery_to}</p>
      {terms.delivery_terms && <p className="break-words">{terms.delivery_terms}</p>}
      {terms.quality_terms && <p>Quality: {terms.quality_terms}</p>}
      {canRespond && (editing ? (
        <form className="grid max-w-lg gap-2" onSubmit={async (event) => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          setSaving(true);
          try {
            await api(`/offers/${offer.id}/counter`, { method: "POST", json: {
              quantity: fields.get("quantity"), unit_id: terms.unit_id,
              price_per_unit: fields.get("price"), price_unit_id: terms.price_unit_id,
              delivery_from: fields.get("from"), delivery_to: fields.get("to"),
              delivery_terms: fields.get("terms"), quality_terms: fields.get("quality"),
            } });
            setEditing(false);
            reload();
            toast.success("Counteroffer sent.");
          } catch (err) {
            toast.error(err instanceof ApiError ? err.message : "Could not send counteroffer.");
          } finally {
            setSaving(false);
          }
        }}>
          <label>Quantity ({terms.unit_code})<Input type="number" name="quantity" defaultValue={terms.quantity} min="0.001" step="0.001" required /></label>
          <label>INR per {terms.price_unit_code}<Input type="number" name="price" defaultValue={terms.price_per_unit} min="0.01" step="0.01" required /></label>
          <label>Pickup from<Input type="date" name="from" defaultValue={terms.delivery_from} required /></label>
          <label>Pickup by<Input type="date" name="to" defaultValue={terms.delivery_to} required /></label>
          <label>Pickup terms<Input name="terms" defaultValue={terms.delivery_terms ?? ""} maxLength={500} required /></label>
          <label>Quality expectations (optional)<Input name="quality" defaultValue={terms.quality_terms ?? ""} maxLength={500} /></label>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={saving}>Send counteroffer</Button>
            <Button type="button" variant="ghost" disabled={saving} onClick={() => setEditing(false)}>Cancel</Button>
          </div>
        </form>
      ) : <Button variant="secondary" className="w-fit" onClick={() => setEditing(true)}>Counteroffer</Button>)}
    </div>
  );
}
