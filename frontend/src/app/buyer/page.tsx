"use client";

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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const STATUS: Record<string, { tone: "success" | "warning" | "danger" | "neutral"; label: string }> = {
  unsubmitted: { tone: "neutral", label: "Verification not started" },
  pending: { tone: "warning", label: "Pending verification" },
  verified: { tone: "success", label: "Verified buyer" },
  rejected: { tone: "danger", label: "Verification rejected" },
  suspended: { tone: "danger", label: "Suspended" },
};

type BuyerDash = {
  verification_status: string;
  open_requirements_count: number;
  matches_count: number;
  pending_offers_count: number;
  active_orders_count: number;
  recent_orders: Array<{ id: string; order_number: string; crop_name: string; agreed_quantity: string; unit_code: string; status: string }>;
};

export default function BuyerDashboard() {
  const { me, refresh } = useAuth();
  const [dash, setDash] = useState<BuyerDash | null>(null);
  const [docType, setDocType] = useState("gst_certificate");
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(() => {
    api<BuyerDash>("/dashboard/buyer")
      .then(setDash)
      .catch(() => setDash(null));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleSubmitVerification(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      toast.error("Please select a document (PDF, JPG, or PNG).");
      return;
    }
    setSubmitting(true);
    try {
      const up = await api<{ media_id: string }>("/media/upload-url", {
        method: "POST",
        json: {
          purpose: "verification_doc",
          content_type: file.type || "application/pdf",
          size_bytes: file.size || 1024,
        },
      });
      await fetch(`/api/v1/media/${up.media_id}/upload`, {
        method: "PUT",
        body: file,
        credentials: "same-origin",
        headers: {
          "X-CSRF-Token": document.cookie.match(/kt_csrf=([^;]+)/)?.[1] ?? "",
        },
      });
      await api(`/media/${up.media_id}/complete`, { method: "POST" });
      await api("/buyer/verification", {
        method: "POST",
        json: { documents: [{ media_asset_id: up.media_id, doc_type: docType }] },
      });
      toast.success("Verification documents submitted for review.");
      await refresh();
      load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not submit verification.");
    } finally {
      setSubmitting(false);
    }
  }

  const b = me?.buyer;
  const st = STATUS[b?.verification_status ?? "unsubmitted"];

  return (
    <>
      <PageHeader
        title={b?.business_name ?? "Your business"}
        eyebrow={<Badge tone={st.tone}>{st.label}</Badge>}
        actions={
          <Button asChild variant="secondary">
            <Link href="/buyer/profile">Business profile</Link>
          </Button>
        }
      />

      {b && !b.can_contact_farmers && (
        <Alert tone="warning" title="Verification required to contact farmers">
          You can browse upcoming crops and draft requirements. Publishing open requirements, enquiries, and offers open
          after a KrishiTech admin verifies your business.
        </Alert>
      )}

      {b && (b.verification_status === "unsubmitted" || b.verification_status === "rejected") && (
        <Card>
          <CardTitle>Submit business verification</CardTitle>
          <form onSubmit={handleSubmitVerification} className="mt-3 flex flex-wrap items-end gap-3">
            <div>
              <Label>Document type</Label>
              <select
                className="h-11 rounded-[10px] border border-border-strong bg-white px-3 text-sm"
                value={docType}
                onChange={(e) => setDocType(e.target.value)}
              >
                <option value="gst_certificate">GST Certificate</option>
                <option value="fssai_licence">FSSAI Licence</option>
                <option value="apmc_licence">APMC Licence</option>
                <option value="shop_establishment">Shop & Establishment</option>
              </select>
            </div>
            <div>
              <Label>File (PDF / JPG / PNG)</Label>
              <Input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </div>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Uploading..." : "Submit for verification"}
            </Button>
          </form>
        </Card>
      )}

      {dash && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatTile value={dash.open_requirements_count} label="Open requirements" />
          <StatTile value={dash.matches_count} label="Crop matches" />
          <StatTile value={dash.pending_offers_count} label="Active offers" tone="harvest" />
          <StatTile value={dash.active_orders_count} label="Active orders" />
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <div className="flex items-center justify-between">
            <CardTitle>Procurement requirements</CardTitle>
            <Link href="/buyer/requirements" className="text-sm font-medium text-forest-700 hover:underline">
              Manage
            </Link>
          </div>
          <p className="mt-2 text-sm text-charcoal-600">
            Create requirements to receive ranked, explainable crop matches from verified availability.
          </p>
          <Button asChild className="mt-4" size="sm">
            <Link href="/buyer/requirements">Go to requirements</Link>
          </Button>
        </Card>
        <Card>
          <div className="flex items-center justify-between">
            <CardTitle>Recent orders</CardTitle>
            <Link href="/buyer/orders" className="text-sm font-medium text-forest-700 hover:underline">
              All orders
            </Link>
          </div>
          {!dash || dash.recent_orders.length === 0 ? (
            <EmptyState title="No orders yet" body="Orders appear when an offer is accepted." />
          ) : (
            <ul className="mt-3 divide-y divide-border-subtle">
              {dash.recent_orders.map((o) => (
                <li key={o.id} className="flex items-center justify-between py-2.5 text-sm">
                  <span>
                    <span className="font-mono text-xs text-charcoal-500">{o.order_number}</span> · {o.crop_name} ({o.agreed_quantity} {o.unit_code})
                  </span>
                  <Badge tone="success">{o.status.replace(/_/g, " ")}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
