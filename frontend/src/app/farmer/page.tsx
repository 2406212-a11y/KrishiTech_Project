"use client";

import { CloudSun, IndianRupee, Sprout } from "lucide-react";

import { PageHeader } from "@/components/kt/page-header";
import { EmptyState } from "@/components/kt/states";
import { Alert } from "@/components/ui/alert";
import { Card, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";

export default function FarmerDashboard() {
  const { me } = useAuth();
  const today = new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });
  const first = me?.full_name.split(" ")[0] ?? "";
  return (
    <>
      <PageHeader eyebrow={today} title={`Namaskar, ${first}`} />
      {!me?.farmer?.district_id && (
        <Alert tone="info" title="Add your district">
          Your district helps us show nearby markets and weather. You can add it on your profile.
        </Alert>
      )}
      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardTitle>Crop cycles</CardTitle>
          <EmptyState title="No crops yet" body="Adding farms, plots and crop cycles arrives in the next release (Phase 3)." />
        </Card>
        <Card>
          <CardTitle>Prices for my crops</CardTitle>
          <EmptyState icon={<IndianRupee className="size-6" />} title="No price data yet" body="Mandi prices, with market, reported date and source, arrive in Phase 5." />
        </Card>
        <Card>
          <CardTitle>Weather</CardTitle>
          <EmptyState icon={<CloudSun className="size-6" />} title="Not connected yet" body="Local forecasts arrive in Phase 6." />
        </Card>
      </div>
      <p className="flex items-center gap-2 text-sm text-charcoal-600">
        <Sprout className="size-4" aria-hidden /> Nothing on this page is sample data: empty sections fill as features are released.
      </p>
    </>
  );
}
