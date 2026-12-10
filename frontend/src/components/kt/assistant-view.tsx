"use client";

import { Send } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { SimulatedBadge } from "@/components/kt/data-badges";
import { PageHeader } from "@/components/kt/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";

type Msg = { id: string; role: string; content: string; citations?: Array<{ title?: string; type?: string }> };
type PendingAct = { id: string; summary: string; status: string };

export function AssistantView() {
  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState<PendingAct | null>(null);
  const [isSim, setIsSim] = useState(false);

  const initConv = useCallback(async () => {
    try {
      const list = await api<Array<{ id: string }>>("/assistant/conversations");
      const id =
        list.length > 0
          ? list[0].id
          : (await api<{ id: string }>("/assistant/conversations", { method: "POST", json: { title: "KrishiTech Assistant" } })).id;
      setConvId(id);
      const detail = await api<{ messages: Msg[] }>(`/assistant/conversations/${id}`);
      setMessages(detail.messages);
    } catch {
      toast.error("Could not load assistant.");
    }
  }, []);

  useEffect(() => {
    void initConv();
  }, [initConv]);

  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!convId || !input.trim()) return;
    const text = input.trim();
    setInput("");
    try {
      const res = await api<{
        user_message_id: string;
        assistant_message_id: string;
        content: string;
        citations: Array<{ title?: string; type?: string }>;
        pending_action: PendingAct | null;
        is_simulated: boolean;
      }>(`/assistant/conversations/${convId}/messages`, { method: "POST", json: { content: text } });
      setIsSim(res.is_simulated);
      setPending(res.pending_action);
      setMessages((prev) => [
        ...prev,
        { id: res.user_message_id, role: "user", content: text },
        { id: res.assistant_message_id, role: "assistant", content: res.content, citations: res.citations },
      ]);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not send message.");
    }
  }

  async function decideAction(decision: "confirm" | "cancel") {
    if (!pending) return;
    try {
      await api(`/assistant/actions/${pending.id}/${decision}`, { method: "POST" });
      toast.success(decision === "confirm" ? "Action confirmed." : "Action cancelled.");
      setPending(null);
    } catch {
      toast.error("Could not update action.");
    }
  }

  return (
    <>
      <PageHeader
        title="AI Assistant"
        eyebrow="Role-aware RAG assistant"
        actions={isSim ? <SimulatedBadge /> : undefined}
      />
      <Card>
        <CardTitle>Conversation</CardTitle>
        <div className="mt-4 space-y-3">
          {messages.length === 0 && (
            <p className="text-sm text-charcoal-500">Ask about your crops, tasks, orders, or agricultural practices.</p>
          )}
          {messages.map((m) => (
            <div key={m.id} className={`rounded-lg p-3 text-sm ${m.role === "user" ? "bg-forest-50 text-charcoal-900" : "bg-cream-50 text-charcoal-800"}`}>
              <p className="font-semibold">{m.role === "user" ? "You" : "KrishiTech Assistant"}</p>
              <p className="mt-1 whitespace-pre-wrap">{m.content}</p>
              {m.citations && m.citations.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1">
                  {m.citations.map((c, i) => (
                    <Badge key={i} tone="neutral">{c.title || c.type}</Badge>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        {pending && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm">
            <span>Proposed action: {pending.summary}</span>
            <div className="flex gap-2">
              <Button size="sm" onClick={() => decideAction("confirm")}>Confirm</Button>
              <Button size="sm" variant="secondary" onClick={() => decideAction("cancel")}>Cancel</Button>
            </div>
          </div>
        )}

        <form onSubmit={send} className="mt-4 flex gap-2">
          <Input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask a question..." />
          <Button type="submit">
            <Send className="size-4" /> Send
          </Button>
        </form>
      </Card>
    </>
  );
}
