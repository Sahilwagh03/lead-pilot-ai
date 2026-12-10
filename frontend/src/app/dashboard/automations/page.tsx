"use client";

import Link from "next/link";
import { Plus, Workflow } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { PRESETS, TRIGGER_LABEL } from "@/components/messaging/automation-presets";
import { useAutomations, useToggleAutomation } from "@/hooks/use-messaging";

export default function AutomationsPage() {
  const { data, isLoading } = useAutomations();
  const toggle = useToggleAutomation();
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Follow-ups</h1>
          <p className="text-sm text-muted-foreground">
            Automatic messages that go out when something happens. They stop as soon as the customer replies.
          </p>
        </div>
        <Button asChild><Link href="/dashboard/automations/edit?id=new&preset=blank"><Plus className="size-4" />New sequence</Link></Button>
      </div>

      {isLoading ? <Skeleton className="h-40 w-full" /> : (
        <div className="grid gap-3 md:grid-cols-2">
          {(data ?? []).map((s) => (
            <Card key={s.id}>
              <CardHeader className="flex-row items-start justify-between gap-3 space-y-0">
                <div>
                  <CardTitle className="text-base"><Link href={`/dashboard/automations/edit?id=${s.id}`} className="hover:underline">{s.name}</Link></CardTitle>
                  <CardDescription>When: {TRIGGER_LABEL[s.trigger_type]} · {s.steps.length} message{s.steps.length === 1 ? "" : "s"}</CardDescription>
                </div>
                <Switch checked={s.is_active} disabled={toggle.isPending} onCheckedChange={(v) => toggle.mutate({ id: s.id, is_active: v })} />
              </CardHeader>
              <CardContent className="flex gap-6 text-sm">
                <div><p className="font-semibold tabular-nums">{s.enrolled_count}</p><p className="text-xs text-muted-foreground">Started</p></div>
                <div><p className="font-semibold tabular-nums">{s.replied_count}</p><p className="text-xs text-muted-foreground">Replied</p></div>
                <div><p className="font-semibold tabular-nums">{s.completed_count}</p><p className="text-xs text-muted-foreground">Finished</p></div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <div className="space-y-3">
        <h2 className="text-sm font-semibold text-muted-foreground">Start from a recipe</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(PRESETS).filter(([k]) => k !== "blank").map(([k, p]) => (
            <Link key={k} href={`/dashboard/automations/edit?id=new&preset=${k}`}
              className="group rounded-xl border p-4 transition-colors hover:border-primary/50 hover:bg-primary/5">
              <Workflow className="mb-2 size-5 text-primary" />
              <p className="font-medium">{p.title}</p>
              <p className="text-xs text-muted-foreground">{p.blurb}</p>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
