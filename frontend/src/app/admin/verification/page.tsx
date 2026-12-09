"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";

type VerifReq = {
  id: string;
  business_name: string;
  submitted_at: string;
  status: string;
  documents: Array<{ media_asset_id: string; doc_type: string }>;
};

export default function AdminVerificationPage() {
  const [reqs, setReqs] = useState<VerifReq[]>([]);
  const load = useCallback(() => {
    api<VerifReq[]>("/admin/verification-requests")
      .then(setReqs)
      .catch(() => toast.error("Could not load verification queue."));
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  async function decide(id: string, decision: "approved" | "rejected") {
    try {
      await api(`/admin/verification-requests/${id}/decide`, { method: "POST", json: { decision } });
      toast.success(`Verification ${decision}.`);
      load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not submit decision.");
    }
  }

  return (
    <>
      <PageHeader title="Buyer verification queue" eyebrow="Admin review" />
      <div className="grid gap-4">
        {reqs.map((r) => (
          <Card key={r.id}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>{r.business_name}</CardTitle>
                <p className="text-sm text-charcoal-600">
                  Submitted {new Date(r.submitted_at).toLocaleDateString()} · {r.documents.length} document(s)
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={r.status === "approved" ? "success" : r.status === "pending" ? "warning" : "danger"}>
                  {r.status}
                </Badge>
                {r.status === "pending" && (
                  <>
                    <Button size="sm" onClick={() => decide(r.id, "approved")}>Approve</Button>
                    <Button size="sm" variant="secondary" onClick={() => decide(r.id, "rejected")}>Reject</Button>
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
