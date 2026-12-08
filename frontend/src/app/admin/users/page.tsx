"use client";

import { MoreHorizontal, Search } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { PageHeader } from "@/components/kt/page-header";
import { EmptyState, ErrorState } from "@/components/kt/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input, NativeSelect } from "@/components/ui/input";
import { CardSkeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type U = {
  id: string; role: string; full_name: string; email: string | null; phone: string | null; status: string;
  created_at: string; last_login_at: string | null; buyer_verification_status: string | null;
};
type Page = { items: U[]; page: number; page_size: number; total: number };

const statusTone = (s: string) => (s === "active" ? "success" : s === "suspended" ? "warning" : "neutral") as "success" | "warning" | "neutral";

export default function AdminUsersPage() {
  const { me } = useAuth();
  const [role, setRole] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState<Page | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [link, setLink] = useState<{ url: string; name: string } | null>(null);
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    const p = new URLSearchParams({ page_size: "50" });
    if (role) p.set("role", role);
    if (q.trim()) p.set("q", q.trim());
    api<Page>(`/admin/users?${p}`).then(setData).catch(setError);
  }, [role, q]);
  useEffect(() => {
    const t = setTimeout(load, 250);
    return () => clearTimeout(t);
  }, [load]);

  async function act(u: U, action: "suspend" | "activate" | "reset" | "signout") {
    try {
      if (action === "reset") {
        const r = await api<{ reset_url: string }>(`/admin/users/${u.id}/password-reset-link`, { method: "POST" });
        setLink({ url: r.reset_url, name: u.full_name });
        return;
      }
      if (action === "signout") await api(`/admin/users/${u.id}/sessions/revoke`, { method: "POST" });
      else await api(`/admin/users/${u.id}`, { method: "PATCH", json: { status: action === "suspend" ? "suspended" : "active" } });
      toast.success("Done.");
      load();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Action failed.");
    }
  }

  async function invite(form: FormData) {
    try {
      const r = await api<{ invite_url: string }>("/admin/invites", { json: { email: form.get("email") } });
      setInviteUrl(r.invite_url);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not create invite.");
    }
  }

  return (
    <>
      <PageHeader
        title="Users"
        description="Farmers, buyers and admins. Admins are added by invitation only."
        actions={
          <Dialog onOpenChange={(o) => !o && setInviteUrl(null)}>
            <InviteDialog inviteUrl={inviteUrl} onInvite={invite} />
          </Dialog>
        }
      />
      <Card className="gap-5">
        <div className="flex flex-wrap gap-3">
          <label className="relative min-w-60 flex-1">
            <span className="sr-only">Search users</span>
            <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-charcoal-600" aria-hidden />
            <Input className="h-11 pl-10" placeholder="Name, email, phone or business" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <NativeSelect aria-label="Filter by role" className="h-11 w-44" value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">All roles</option>
            <option value="farmer">Farmers</option>
            <option value="buyer">Buyers</option>
            <option value="admin">Admins</option>
          </NativeSelect>
        </div>
        {error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={load} />
        ) : !data ? (
          <CardSkeleton lines={5} />
        ) : data.items.length === 0 ? (
          <EmptyState title="No users match" body="Try another search or role." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="text-charcoal-600">
                <tr>
                  <th className="py-2 pr-3 font-semibold">Name</th>
                  <th className="pr-3 font-semibold">Role</th>
                  <th className="pr-3 font-semibold">Contact</th>
                  <th className="pr-3 font-semibold">Status</th>
                  <th className="pr-3 font-semibold">Joined</th>
                  <th className="sr-only">Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((u) => (
                  <tr key={u.id} className="border-t border-line">
                    <td className="py-3 pr-3 font-medium">{u.full_name}</td>
                    <td className="pr-3">
                      <span className="capitalize">{u.role}</span>
                      {u.buyer_verification_status && <span className="block text-xs text-charcoal-600">{u.buyer_verification_status}</span>}
                    </td>
                    <td className="pr-3 text-charcoal-600">{u.email ?? u.phone}</td>
                    <td className="pr-3"><Badge tone={statusTone(u.status)}>{u.status}</Badge></td>
                    <td className="tabular pr-3 text-charcoal-600">{new Date(u.created_at).toLocaleDateString("en-IN")}</td>
                    <td className="text-right">
                      {u.id !== me?.id && (
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button variant="ghost" size="sm" aria-label={`Actions for ${u.full_name}`}><MoreHorizontal /></Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            <DropdownMenuItem onSelect={() => act(u, "reset")}>Create password reset link</DropdownMenuItem>
                            <DropdownMenuItem onSelect={() => act(u, "signout")}>Sign out everywhere</DropdownMenuItem>
                            <DropdownMenuSeparator />
                            {u.status === "active" ? (
                              <DropdownMenuItem className="text-danger-700" onSelect={() => act(u, "suspend")}>Suspend account</DropdownMenuItem>
                            ) : (
                              <DropdownMenuItem onSelect={() => act(u, "activate")}>Reactivate account</DropdownMenuItem>
                            )}
                          </DropdownMenuContent>
                        </DropdownMenu>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="pt-3 text-xs text-charcoal-600">{data.total} user(s)</p>
          </div>
        )}
      </Card>
      <Dialog open={!!link} onOpenChange={(o) => !o && setLink(null)}>
        {link && (
          <DialogContent title="One-time reset link" description={`Give this link to ${link.name} in person or by phone. It works once and expires in 24 hours. It is not shown again.`}>
            <Input readOnly value={link.url} onFocus={(e) => e.currentTarget.select()} aria-label="Reset link" />
            <Button onClick={() => navigator.clipboard?.writeText(link.url).then(() => toast.success("Copied."))}>Copy link</Button>
          </DialogContent>
        )}
      </Dialog>
    </>
  );
}


function InviteDialog({ inviteUrl, onInvite }: { inviteUrl: string | null; onInvite: (f: FormData) => void }) {
  return (
    <>
      <DialogTrigger asChild>
        <Button>Invite admin</Button>
      </DialogTrigger>
      <DialogContent title="Invite an admin" description="The person receives a single-use link valid for 48 hours.">
        {inviteUrl ? (
          <>
            <Input readOnly value={inviteUrl} aria-label="Invite link" onFocus={(e) => e.currentTarget.select()} />
            <Button onClick={() => navigator.clipboard?.writeText(inviteUrl).then(() => toast.success("Copied."))}>Copy link</Button>
          </>
        ) : (
          <form action={onInvite} className="flex flex-col gap-3">
            <Input name="email" type="email" required placeholder="name@example.com" aria-label="Email" />
            <Button type="submit">Create invite link</Button>
          </form>
        )}
      </DialogContent>
    </>
  );
}
