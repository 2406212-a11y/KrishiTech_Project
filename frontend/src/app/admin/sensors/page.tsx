"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { SimulatedBadge } from "@/components/kt/data-badges";
import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";

type Sensor = {
  id: string;
  serial_number: string;
  model: string;
  plot_id: string | null;
  status: string;
  is_simulated: boolean;
  last_seen_at: string | null;
};

export default function AdminSensorsPage() {
  const [sensors, setSensors] = useState<Sensor[]>([]);
  const [serial, setSerial] = useState("");
  const [isSim, setIsSim] = useState(true);
  const [lastToken, setLastToken] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Sensor[]>("/admin/sensors").then(setSensors).catch(() => toast.error("Could not load sensors."));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function register(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await api<{ device_token: string }>("/admin/sensors", {
        method: "POST",
        json: { serial_number: serial, is_simulated: isSim },
      });
      setLastToken(res.device_token);
      setSerial("");
      toast.success("Sensor registered.");
      load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not register sensor.");
    }
  }

  async function simulate(id: string) {
    try {
      await api(`/admin/sensors/${id}/simulate`, { method: "POST", json: { count: 6 } });
      toast.success("Simulated readings generated.");
      load();
    } catch {
      toast.error("Simulation failed.");
    }
  }

  return (
    <>
      <PageHeader title="ESP32 Soil Sensors" eyebrow="IoT fleet management" />
      <Card>
        <CardTitle>Register sensor device</CardTitle>
        <form onSubmit={register} className="mt-3 flex flex-wrap items-end gap-3">
          <div>
            <Label>Serial number</Label>
            <Input value={serial} onChange={(e) => setSerial(e.target.value)} required placeholder="ESP32-GOA-001" />
          </div>
          <label className="flex items-center gap-2 pb-2 text-sm">
            <input type="checkbox" checked={isSim} onChange={(e) => setIsSim(e.target.checked)} />
            Simulated device
          </label>
          <Button type="submit">Register</Button>
        </form>
        {lastToken && (
          <p className="mt-3 rounded bg-cream-50 p-2 font-mono text-xs">
            Device token (shown once): {lastToken}
          </p>
        )}
      </Card>

      <div className="grid gap-4">
        {sensors.map((s) => (
          <Card key={s.id}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>{s.serial_number}</CardTitle>
                <p className="text-sm text-charcoal-600">
                  {s.model} · Last seen: {s.last_seen_at ? new Date(s.last_seen_at).toLocaleString() : "Never"}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {s.is_simulated && <SimulatedBadge />}
                <Badge tone="success">{s.status}</Badge>
                <Button size="sm" variant="secondary" onClick={() => simulate(s.id)}>Simulate readings</Button>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}
