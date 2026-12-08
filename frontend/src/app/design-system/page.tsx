"use client";

import { Leaf } from "lucide-react";
import { useState } from "react";

import { EstimateBadge, LifecycleBadge, SimulatedBadge, SourceLine } from "@/components/kt/data-badges";
import { PageHeader } from "@/components/kt/page-header";
import { StatTile } from "@/components/kt/stat-tile";
import { EmptyState, ErrorState } from "@/components/kt/states";
import { Brand } from "@/components/layout/brand";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { FormField } from "@/components/ui/form-field";
import { Input, NativeSelect } from "@/components/ui/input";
import { CardSkeleton, Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";

const SWATCHES = [
  ["forest-950", "#0B2A20"], ["forest-800", "#14503A"], ["forest-700", "#1B5E43"], ["leaf-600", "#3E8E3A"],
  ["leaf-500", "#5BAA4A"], ["soft-100", "#E6F2E0"], ["offwhite", "#FAF8F3"], ["charcoal-900", "#1E2420"],
  ["charcoal-600", "#56605A"], ["gold-500", "#D9A21B"], ["gold-100", "#FBF1D6"], ["warning-700", "#B54708"],
  ["danger-700", "#B42318"], ["info-700", "#1D5FA8"], ["sim-700", "#6B4FA0"],
] as const;

export default function DesignSystemPage() {
  const [loading, setLoading] = useState(false);
  return (
    <main id="main" className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-8 sm:px-8">
      <div className="flex items-center justify-between"><Brand /><SimulatedBadge label="Component preview" /></div>
      <PageHeader title="KrishiTech design system" description="Reusable components with the agreed tokens (UI_DESIGN_SYSTEM.md). Content below is illustrative." />

      <Card>
        <CardTitle>Colour tokens</CardTitle>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {SWATCHES.map(([n, hex]) => (
            <div key={n} className="flex flex-col gap-1.5">
              <span className="h-12 rounded-[10px] border border-line" style={{ background: hex }} />
              <span className="text-xs font-semibold">{n}</span>
              <span className="tabular text-xs text-charcoal-600">{hex}</span>
            </div>
          ))}
        </div>
      </Card>

      <Card>
        <CardTitle>Buttons</CardTitle>
        <div className="flex flex-wrap gap-3">
          <Button>Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="gold">Harvest</Button>
          <Button variant="danger">Danger</Button>
          <Button loading={loading} onClick={() => { setLoading(true); setTimeout(() => setLoading(false), 1200); }}>Loading state</Button>
          <Button size="sm">Small</Button>
          <Button size="icon" aria-label="Icon button"><Leaf /></Button>
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardTitle>Form fields</CardTitle>
          <FormField id="ds-name" label="Full name" hint="As on your Aadhaar or bank account."><Input placeholder="Niraj Naik" /></FormField>
          <FormField id="ds-phone" label="Mobile number" error="Enter a valid mobile number, e.g. 98765 43210."><Input defaultValue="12345" /></FormField>
          <FormField id="ds-unit" label="Unit" optional><NativeSelect><option>quintal</option><option>kg</option></NativeSelect></FormField>
        </Card>
        <Card>
          <CardTitle>Badges and data honesty</CardTitle>
          <div className="flex flex-wrap gap-2">
            <Badge tone="success">Verified buyer</Badge><Badge tone="warning">Pending verification</Badge>
            <Badge tone="danger">Failed</Badge><Badge tone="info">WhatsApp</Badge><Badge>Draft</Badge>
            <EstimateBadge /><SimulatedBadge /><LifecycleBadge type="perennial" /><LifecycleBadge type="annual_multi_harvest" />
          </div>
          <SourceLine source="AGMARKNET import" reportedDate="26 Nov 2026" stale />
        </Card>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <StatTile value="3" label="Open requirements" />
        <StatTile value="2" label="Offers waiting for you" tone="harvest" />
        <StatTile value="1" label="Overdue task" tone="warning" />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Alert tone="info" title="Information">Neutral guidance.</Alert>
        <Alert tone="success" title="Saved">It is on your dashboard now.</Alert>
        <Alert tone="warning" title="Price may be out of date">Reported 12 days ago.</Alert>
        <Alert tone="danger" title="Couldn't save">Check your connection and try again.</Alert>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <EmptyState title="No crops yet" body="Add your first crop to start tracking." action={<Button size="sm">Add crop</Button>} />
        <ErrorState message="The server did not respond." requestId="9f2c1a…" onRetry={() => toast("Retrying…")} />
        <CardSkeleton />
      </div>

      <Card>
        <CardHeader>
          <div><CardTitle>Dialog and toast</CardTitle><CardDescription>Focus is trapped in dialogs; Escape closes them.</CardDescription></div>
        </CardHeader>
        <div className="flex flex-wrap gap-3">
          <Dialog>
            <DialogTrigger asChild><Button variant="secondary">Open dialog</Button></DialogTrigger>
            <DialogContent title="Confirm update" description="Okra · Plot B → Flowering, 8 Dec">
              <Button>Confirm</Button>
            </DialogContent>
          </Dialog>
          <Button variant="secondary" onClick={() => toast.success("Profile saved.")}>Show toast</Button>
        </div>
        <div className="flex gap-3"><Skeleton className="h-10 w-40" /><Skeleton className="h-10 w-24" /></div>
      </Card>
    </main>
  );
}
