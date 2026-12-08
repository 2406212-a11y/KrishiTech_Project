"use client";

import Link from "next/link";

import { PageHeader } from "@/components/kt/page-header";
import { EmptyState } from "@/components/kt/states";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";

const STATUS: Record<string, { tone: "success" | "warning" | "danger" | "neutral"; label: string }> = {
  unsubmitted: { tone: "neutral", label: "Verification not started" },
  pending: { tone: "warning", label: "Pending verification" },
  verified: { tone: "success", label: "Verified buyer" },
  rejected: { tone: "danger", label: "Verification rejected" },
  suspended: { tone: "danger", label: "Suspended" },
};

export default function BuyerDashboard() {
  const { me } = useAuth();
  const b = me?.buyer;
  const st = STATUS[b?.verification_status ?? "unsubmitted"];
  return (
    <>
      <PageHeader title={b?.business_name ?? "Your business"} eyebrow={<Badge tone={st.tone}>{st.label}</Badge>} />
      {b && !b.can_contact_farmers && (
        <Alert tone="warning" title="What you can do while we check">
          You can browse upcoming crops and price benchmarks. Contacting farmers, enquiries and offers open after a KrishiTech
          admin verifies your business. Document upload for verification arrives in the next release.
        </Alert>
      )}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardTitle>Procurement requirements</CardTitle>
          <EmptyState title="No requirements yet" body="Creating requirements and seeing matches arrives in Phase 4." />
        </Card>
        <Card>
          <CardTitle>Orders</CardTitle>
          <EmptyState title="No orders yet" body="Offers and orders arrive in Phase 4." />
        </Card>
      </div>
      <Button asChild variant="secondary" className="self-start">
        <Link href="/buyer/profile">Edit business profile</Link>
      </Button>
    </>
  );
}
