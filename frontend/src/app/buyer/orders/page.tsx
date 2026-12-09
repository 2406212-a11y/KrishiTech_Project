"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";

type OrderItem = {
  id: string;
  order_number: string;
  farmer_name: string;
  crop_name: string;
  agreed_quantity: string;
  allocated_quantity: string;
  unit_code: string;
  agreed_total: string;
  status: string;
};

export default function BuyerOrdersPage() {
  const [orders, setOrders] = useState<OrderItem[]>([]);
  const load = useCallback(() => {
    api<OrderItem[]>("/orders").then(setOrders).catch(() => toast.error("Could not load orders."));
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  async function updateStatus(id: string, status: string) {
    try {
      await api(`/orders/${id}/status`, { method: "POST", json: { status } });
      toast.success("Order updated.");
      load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not update order.");
    }
  }

  return (
    <>
      <PageHeader title="Procurement orders" eyebrow="Fulfilment" />
      <div className="grid gap-4">
        {orders.map((o) => (
          <Card key={o.id}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-mono text-xs text-charcoal-500">{o.order_number}</p>
                <CardTitle>{o.crop_name} · {o.agreed_quantity} {o.unit_code} (INR {o.agreed_total})</CardTitle>
                <p className="text-sm text-charcoal-600">Farmer: {o.farmer_name} · Allocated: {o.allocated_quantity} {o.unit_code}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone="success">{o.status.replace(/_/g, " ")}</Badge>
                {o.status === "in_transit" && <Button size="sm" onClick={() => updateStatus(o.id, "delivered")}>Confirm delivery</Button>}
                {o.status === "delivered" && <Button size="sm" onClick={() => updateStatus(o.id, "completed")}>Complete order</Button>}
              </div>
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}
