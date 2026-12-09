"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";

type ImportJob = {
  id: string;
  source_code: string;
  file_name: string;
  status: string;
  rows_total: number;
  rows_new: number;
  rows_quarantined: number;
  rows_flagged: number;
};
type QuarantineItem = {
  id: number;
  reason_codes: string[];
  raw: Record<string, unknown>;
  status: string;
};

export default function AdminMarketDataPage() {
  const [jobs, setJobs] = useState<ImportJob[]>([]);
  const [quarantine, setQuarantine] = useState<QuarantineItem[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [sourceCode, setSourceCode] = useState("agmarknet_import");

  const load = useCallback(async () => {
    try {
      const [j, q] = await Promise.all([
        api<ImportJob[]>("/admin/imports"),
        api<QuarantineItem[]>("/admin/quarantine?status=pending_review"),
      ]);
      setJobs(j);
      setQuarantine(q);
    } catch {
      toast.error("Could not load market data status.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    try {
      const up = await api<{ media_id: string }>("/media/upload-url", {
        method: "POST",
        json: { purpose: "import_file", content_type: "text/csv", size_bytes: file.size || 100 },
      });
      await fetch(`/api/v1/media/${up.media_id}/upload`, {
        method: "PUT",
        body: file,
        credentials: "same-origin",
        headers: { "X-CSRF-Token": document.cookie.match(/kt_csrf=([^;]+)/)?.[1] ?? "" },
      });
      await api(`/media/${up.media_id}/complete`, { method: "POST" });
      const job = await api<ImportJob>("/admin/imports", {
        method: "POST",
        json: { media_id: up.media_id, source_code: sourceCode },
      });
      await api(`/admin/imports/${job.id}/profile`, { method: "POST" });
      await api(`/admin/imports/${job.id}/commit`, { method: "POST" });
      toast.success("CSV imported.");
      setFile(null);
      await load();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Import failed.");
    }
  }

  async function syncDatagov() {
    try {
      const res = await api<{ status: string; error?: string }>("/admin/sync/datagov", { method: "POST" });
      if (res.status === "succeeded") toast.success("data.gov.in sync completed.");
      else toast.info(`Sync status: ${res.status} (${res.error ?? ""})`);
    } catch {
      toast.error("Sync failed.");
    }
  }

  async function reviewQuarantine(id: number, action: "release" | "reject") {
    try {
      await api(`/admin/quarantine/${id}/${action}`, { method: "POST", json: { note: "Admin review" } });
      toast.success(`Quarantine row ${action}d.`);
      await load();
    } catch {
      toast.error("Action failed.");
    }
  }

  return (
    <>
      <PageHeader
        title="Market data imports & sync"
        eyebrow="AGMARKNET & data.gov.in"
        actions={<Button variant="secondary" onClick={syncDatagov}>Sync data.gov.in</Button>}
      />

      <Card>
        <CardTitle>Import historical CSV</CardTitle>
        <form onSubmit={handleUpload} className="mt-3 flex flex-wrap items-end gap-3">
          <select className="h-11 rounded-[10px] border border-border-strong bg-white px-3 text-sm" value={sourceCode} onChange={(e) => setSourceCode(e.target.value)}>
            <option value="agmarknet_import">AGMARKNET Historical</option>
            <option value="manual_daily_upload">Manual Daily Upload</option>
            <option value="krishlal_raw">Krishlal Raw</option>
            <option value="krishlal_cleaned">Krishlal Cleaned</option>
          </select>
          <Input type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <Button type="submit" disabled={!file}>Upload & import</Button>
        </form>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardTitle>Import jobs</CardTitle>
          <div className="mt-3 divide-y divide-border-subtle text-sm">
            {jobs.map((j) => (
              <div key={j.id} className="py-2.5">
                <div className="flex justify-between font-semibold">
                  <span>{j.file_name}</span>
                  <Badge tone={j.rows_quarantined > 0 ? "warning" : "success"}>{j.status}</Badge>
                </div>
                <p className="text-xs text-charcoal-600">
                  Total: {j.rows_total} · New: {j.rows_new} · Flagged: {j.rows_flagged} · Quarantined: {j.rows_quarantined}
                </p>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardTitle>Quarantine review ({quarantine.length})</CardTitle>
          <div className="mt-3 divide-y divide-border-subtle text-sm">
            {quarantine.map((q) => (
              <div key={q.id} className="py-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs">{q.reason_codes.join(", ")}</span>
                  <div className="flex gap-2">
                    <Button size="sm" onClick={() => reviewQuarantine(q.id, "release")}>Release</Button>
                    <Button size="sm" variant="secondary" onClick={() => reviewQuarantine(q.id, "reject")}>Reject</Button>
                  </div>
                </div>
                <p className="mt-1 truncate text-xs text-charcoal-600">{JSON.stringify(q.raw)}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </>
  );
}
