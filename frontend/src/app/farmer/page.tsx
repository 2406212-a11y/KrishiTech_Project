"use client";

import { CheckCircle2, ClipboardList, MapPin, Package, Plus, Sprout } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { StatTile } from "@/components/kt/stat-tile";
import { EmptyState } from "@/components/kt/states";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type DashboardData = {
  active_cycles_count: number;
  farms_count: number;
  pending_tasks_count: number;
  overdue_tasks_count: number;
  available_lots_count: number;
  active_cycles: Array<{
    id: string;
    crop_name: string;
    farm_name: string;
    plot_name: string;
    lifecycle_type: string;
    reported_stage: string | null;
    estimated_stage: string | null;
    status: string;
    current_season_label: string | null;
  }>;
  upcoming_tasks: Array<{
    id: string;
    title: string;
    due_date: string;
    is_overdue: boolean;
    status: string;
  }>;
  recent_lots: Array<{
    id: string;
    lot_code: string;
    crop_name: string;
    available_quantity: string;
    unit_code: string;
    grade: string | null;
  }>;
};

export default function FarmerDashboard() {
  const { me } = useAuth();
  const [data, setData] = useState<DashboardData | null>(null);

  const load = useCallback(() => {
    api<DashboardData>("/dashboard/farmer")
      .then(setData)
      .catch(() => setData(null));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function markDone(taskId: string) {
    try {
      await api(`/tasks/${taskId}`, { method: "PATCH", json: { status: "done" } });
      toast.success("Task marked done.");
      load();
    } catch {
      toast.error("Could not update task.");
    }
  }

  const today = new Date().toLocaleDateString("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "Asia/Kolkata",
  });
  const first = me?.full_name.split(" ")[0] ?? "";

  return (
    <>
      <PageHeader
        eyebrow={today}
        title={`Namaskar, ${first}`}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="secondary">
              <Link href="/farmer/farms">
                <MapPin className="size-4" /> My farms
              </Link>
            </Button>
            <Button asChild>
              <Link href="/farmer/crops">
                <Plus className="size-4" /> Start crop cycle
              </Link>
            </Button>
          </div>
        }
      />

      {!me?.farmer?.district_id && (
        <Alert tone="info" title="Add your district">
          Your district helps us show nearby markets and weather. You can add it on your profile.
        </Alert>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {data ? (
          <>
            <StatTile value={data.farms_count} label="Farms" />
            <StatTile value={data.active_cycles_count} label="Active crop cycles" />
            <StatTile
              value={data.pending_tasks_count}
              label={data.overdue_tasks_count > 0 ? `Tasks (${data.overdue_tasks_count} overdue)` : "Pending tasks"}
              tone={data.overdue_tasks_count > 0 ? "harvest" : "default"}
            />
            <StatTile value={data.available_lots_count} label="Available produce lots" />
          </>
        ) : (
          [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[92px]" />)
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between">
            <CardTitle>Active crop cycles</CardTitle>
            <Link href="/farmer/crops" className="text-sm font-medium text-forest-700 hover:underline">
              View all
            </Link>
          </div>
          {!data ? (
            <Skeleton className="mt-4 h-28" />
          ) : data.active_cycles.length === 0 ? (
            <EmptyState
              icon={<Sprout className="size-6" />}
              title="No active crop cycles"
              body="Add a farm and plot first, then start tracking a crop cycle."
            />
          ) : (
            <div className="mt-4 divide-y divide-border-subtle">
              {data.active_cycles.map((c) => (
                <Link
                  key={c.id}
                  href={`/farmer/crops/${c.id}`}
                  className="flex items-center justify-between py-3 transition hover:bg-cream-50/70"
                >
                  <div>
                    <p className="font-semibold text-charcoal-900">
                      {c.crop_name} {c.current_season_label ? `(${c.current_season_label})` : ""}
                    </p>
                    <p className="text-sm text-charcoal-600">
                      {c.farm_name} · {c.plot_name}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {(c.reported_stage || c.estimated_stage) && (
                      <Badge tone="neutral">{(c.reported_stage || c.estimated_stage || "").replace(/_/g, " ")}</Badge>
                    )}
                    <Badge tone="success">{c.status.replace(/_/g, " ")}</Badge>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card>
          <div className="flex items-center justify-between">
            <CardTitle>Upcoming tasks</CardTitle>
            <Link href="/farmer/tasks" className="text-sm font-medium text-forest-700 hover:underline">
              All tasks
            </Link>
          </div>
          {!data ? (
            <Skeleton className="mt-4 h-28" />
          ) : data.upcoming_tasks.length === 0 ? (
            <EmptyState icon={<ClipboardList className="size-6" />} title="No pending tasks" body="You're all caught up." />
          ) : (
            <ul className="mt-4 divide-y divide-border-subtle">
              {data.upcoming_tasks.map((t) => (
                <li key={t.id} className="flex items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-charcoal-900">{t.title}</p>
                    <p className="text-xs text-charcoal-600">
                      Due {t.due_date}{" "}
                      {t.is_overdue && <span className="font-semibold text-red-700">· Overdue</span>}
                    </p>
                  </div>
                  <Button size="sm" variant="ghost" onClick={() => markDone(t.id)} aria-label={`Mark ${t.title} done`}>
                    <CheckCircle2 className="size-4 text-forest-700" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {data && data.recent_lots.length > 0 && (
        <Card>
          <div className="flex items-center justify-between">
            <CardTitle>Recent produce lots</CardTitle>
            <Link href="/farmer/harvest" className="text-sm font-medium text-forest-700 hover:underline">
              View all lots
            </Link>
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {data.recent_lots.map((l) => (
              <div key={l.id} className="rounded-lg border border-border-subtle p-3">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-charcoal-600">{l.lot_code}</span>
                  {l.grade && <Badge tone="neutral">Grade {l.grade}</Badge>}
                </div>
                <p className="mt-1 font-semibold text-charcoal-900">{l.crop_name}</p>
                <p className="text-sm text-forest-700">
                  <Package className="mr-1 inline size-3.5" />
                  {l.available_quantity} {l.unit_code} available
                </p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </>
  );
}
