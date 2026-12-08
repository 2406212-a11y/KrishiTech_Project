"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ChangePasswordCard, SessionsCard } from "@/components/kt/account-security";
import { PageHeader } from "@/components/kt/page-header";
import { StatTile } from "@/components/kt/stat-tile";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

type Page = { total: number };

export default function AdminDashboard() {
  const [counts, setCounts] = useState<Record<string, number> | null>(null);
  useEffect(() => {
    Promise.all(
      ["farmer", "buyer", "admin"].map((r) => api<Page>(`/admin/users?role=${r}&page_size=1`).then((p) => [r, p.total] as const)),
    )
      .then((pairs) => setCounts(Object.fromEntries(pairs)))
      .catch(() => setCounts({}));
  }, []);
  return (
    <>
      <PageHeader
        title="Admin dashboard"
        actions={
          <Button asChild variant="secondary">
            <Link href="/admin/users">Manage users</Link>
          </Button>
        }
      />
      <div className="grid gap-4 sm:grid-cols-3">
        {counts ? (
          <>
            <StatTile value={counts.farmer ?? "—"} label="Farmers" />
            <StatTile value={counts.buyer ?? "—"} label="Buyers" tone="harvest" />
            <StatTile value={counts.admin ?? "—"} label="Admins" />
          </>
        ) : (
          [0, 1, 2].map((i) => <Skeleton key={i} className="h-[92px]" />)
        )}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <ChangePasswordCard />
        <SessionsCard />
      </div>
    </>
  );
}
