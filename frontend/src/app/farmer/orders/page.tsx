"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";

type OrderItem = {
  id: string;
  order_number: string;
  buyer_name: string;
  crop_name: string;
  agreed_quantity: string;
  allocated_quantity: string;
  unit_code: string;
  agreed_total: string;
  status: string;
};
type LotItem = { id: string; lot_code: string; crop_name: string; available_quantity: string; unit_code: string };

export default function FarmerOrdersPage() {
  const [orders, setOrders] = useState<OrderItem[]>([]);
  const [lots, setLots] = useState<LotItem[]>([]);
  const [allocLot, setAllocLot] = useState<Record<string, string>>({});
  const [allocQty, setAllocQty] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    try {
      const [o, l] = await Promise.all([api<OrderItem[]>("/orders"), api<LotItem[]>("/produce-lots")]);
      setOrders(o);
      setLots(l.filter((x) => Number(x.available_quantity) > 0));
    } catch {
      toast.error("Could not load orders.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function allocate(orderId: string) {
    const lotId = allocLot[orderId] || lots[0]?.id;
    const qty = allocQty[orderId];
    if (!lotId || !qty) {
      toast.error("Select a lot and enter quantity.");
      return;
    }
    try {
      await api(`/orders/${orderId}/allocations`, { method: "POST", json: { lot_id: lotId, quantity: Number(qty) } });
      toast.success("Lot allocated.");
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not allocate lot.");
    }
  }

  async function updateStatus(orderId: string, status: string) {
    try {
      await api(`/orders/${orderId}/status`, { method: "POST", json: { status } });
      toast.success("Order status updated.");
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not update order.");
    }
  }

  return (
    <>
      <PageHeader title="Orders & fulfilment" eyebrow="Procurement orders" />
      <div className="grid gap-4">
        {orders.map((o) => (
          <Card key={o.id}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-mono text-xs text-charcoal-500">{o.order_number}</p>
                <CardTitle>{o.crop_name} · {o.agreed_quantity} {o.unit_code} (INR {o.agreed_total})</CardTitle>
                <p className="text-sm text-charcoal-600">Buyer: {o.buyer_name} · Allocated: {o.allocated_quantity} / {o.agreed_quantity} {o.unit_code}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone="success">{o.status.replace(/_/g, " ")}</Badge>
                {o.status === "allocated" && <Button size="sm" onClick={() => updateStatus(o.id, "ready_for_pickup")}>Ready for pickup</Button>}
                {o.status === "ready_for_pickup" && <Button size="sm" onClick={() => updateStatus(o.id, "in_transit")}>Mark dispatched</Button>}
              </div>
            </div>
            {(o.status === "confirmed" || o.status === "partially_allocated") && lots.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-border-subtle pt-3">
                <select
                  className="h-9 rounded-lg border border-border-strong bg-white px-2 text-sm"
                  value={allocLot[o.id] ?? lots[0]?.id ?? ""}
                  onChange={(e) => setAllocLot((p) => ({ ...p, [o.id]: e.target.value }))}
                >
                  {lots.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.lot_code} ({l.crop_name} · {l.available_quantity} {l.unit_code})
                    </option>
                  ))}
                </select>
                <Input
                  type="number"
                  step="0.01"
                  min="0.01"
                  placeholder="Qty"
                  className="h-9 w-28"
                  value={allocQty[o.id] ?? ""}
                  onChange={(e) => setAllocQty((p) => ({ ...p, [o.id]: e.target.value }))}
                />
                <Button size="sm" variant="secondary" onClick={() => allocate(o.id)}>Allocate lot</Button>
              </div>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
