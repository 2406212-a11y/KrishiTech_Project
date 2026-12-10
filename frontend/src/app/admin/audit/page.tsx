"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Card, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";

type AuditItem = {
  id: number;
  action: string;
  actor_type: string;
  entity_type: string | null;
  entity_id: string | null;
  created_at: string;
};

export default function AdminAuditPage() {
  const [logs, setLogs] = useState<AuditItem[]>([]);
  useEffect(() => {
    api<AuditItem[]>("/admin/audit-logs")
      .then(setLogs)
      .catch(() => toast.error("Could not load audit log."));
  }, []);

  return (
    <>
      <PageHeader title="Audit log" eyebrow="System activity" />
      <Card>
        <CardTitle>Recent audited events</CardTitle>
        <div className="mt-3 divide-y divide-border-subtle text-sm">
          {logs.map((l) => (
            <div key={l.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <div>
                <span className="font-mono font-semibold text-charcoal-900">{l.action}</span>
                {l.entity_type && (
                  <span className="ml-2 text-xs text-charcoal-600">
                    {l.entity_type} {l.entity_id ?? ""}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                <Badge tone="neutral">{l.actor_type}</Badge>
                <span className="text-xs text-charcoal-500">{new Date(l.created_at).toLocaleString()}</span>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </>
  );
}
