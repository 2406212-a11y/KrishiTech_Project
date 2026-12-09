"use client";

import { CheckCircle2, ClipboardList, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/kt/page-header";
import { EmptyState } from "@/components/kt/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

type TaskItem = {
  id: string;
  title: string;
  description: string | null;
  due_date: string;
  status: string;
  is_overdue: boolean;
  origin: string;
};

export default function FarmerTasksPage() {
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [title, setTitle] = useState("");
  const [dueDate, setDueDate] = useState(() => new Date().toISOString().slice(0, 10));

  const load = useCallback(async () => {
    try {
      setTasks(await api<TaskItem[]>("/tasks"));
    } catch {
      toast.error("Could not load tasks.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api("/tasks", { method: "POST", json: { title, due_date: dueDate } });
      setTitle("");
      toast.success("Task added.");
      await load();
    } catch {
      toast.error("Could not create task.");
    }
  }

  async function setStatus(id: string, status: string) {
    try {
      await api(`/tasks/${id}`, { method: "PATCH", json: { status } });
      await load();
    } catch {
      toast.error("Could not update task.");
    }
  }

  return (
    <>
      <PageHeader title="Tasks & reminders" eyebrow="Field schedule" />
      <Card>
        <CardTitle>Add task</CardTitle>
        <form onSubmit={handleCreate} className="mt-3 flex flex-wrap items-end gap-3">
          <div className="min-w-[220px] flex-1">
            <Label>Task title</Label>
            <Input value={title} onChange={(e) => setTitle(e.target.value)} required placeholder="e.g. Check drip lines" />
          </div>
          <div>
            <Label>Due date</Label>
            <Input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} required />
          </div>
          <Button type="submit">
            <Plus className="size-4" /> Add
          </Button>
        </form>
      </Card>

      {tasks.length === 0 ? (
        <Card>
          <EmptyState icon={<ClipboardList className="size-6" />} title="No tasks yet" body="Tasks from crop calendars and your own reminders appear here." />
        </Card>
      ) : (
        <Card>
          <ul className="divide-y divide-border-subtle">
            {tasks.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <p className="font-medium text-charcoal-900">{t.title}</p>
                  <p className="text-xs text-charcoal-600">
                    Due {t.due_date} · {t.origin}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {t.is_overdue && <Badge tone="danger">Overdue</Badge>}
                  <Badge tone={t.status === "done" ? "success" : "neutral"}>{t.status}</Badge>
                  {t.status === "pending" && (
                    <Button size="sm" variant="secondary" onClick={() => setStatus(t.id, "done")}>
                      <CheckCircle2 className="size-4" /> Done
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
