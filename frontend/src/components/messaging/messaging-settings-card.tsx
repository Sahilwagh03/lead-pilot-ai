"use client";

import { useState } from "react";
import { Loader2, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { type MessagingSettings, useMessagingSettings, useUpdateMessagingSettings } from "@/hooks/use-messaging";

const list = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);

export function MessagingSettingsCard() {
  const { data, isLoading } = useMessagingSettings();
  if (isLoading || !data) {
    return (
      <Card>
        <CardContent className="flex items-center gap-2 py-10 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" /> Loading messaging settings…
        </CardContent>
      </Card>
    );
  }
  return <SettingsForm initial={data} />;
}

function SettingsForm({ initial }: { initial: MessagingSettings }) {
  const save = useUpdateMessagingSettings();
  const [form, setForm] = useState<MessagingSettings>(initial);
  const [optOut, setOptOut] = useState(initial.opt_out_keywords.join(", "));
  const [optIn, setOptIn] = useState(initial.opt_in_keywords.join(", "));
  const [testers, setTesters] = useState(initial.test_recipients.join(", "));

  const set = <K extends keyof MessagingSettings>(k: K, v: MessagingSettings[K]) => setForm({ ...form, [k]: v });
  const submit = () =>
    save.mutate({
      ...form,
      opt_out_keywords: list(optOut),
      opt_in_keywords: list(optIn),
      test_recipients: list(testers),
    });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <ShieldCheck className="size-4 text-primary" /> Messaging &amp; compliance
        </CardTitle>
        <CardDescription>
          How campaigns and follow-ups are sent: speed, limits, quiet hours and how customers unsubscribe.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-4">
            <div>
              <Label>Quiet hours</Label>
              <p className="text-xs text-muted-foreground">
                Off by default. When on, messages wait until quiet hours end.
              </p>
            </div>
            <Switch checked={form.quiet_hours_enabled} onCheckedChange={(v) => set("quiet_hours_enabled", v)} />
          </div>
          {form.quiet_hours_enabled && (
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <Label className="text-xs">From</Label>
                <Input type="time" value={form.quiet_hours_start} onChange={(e) => set("quiet_hours_start", e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Until</Label>
                <Input type="time" value={form.quiet_hours_end} onChange={(e) => set("quiet_hours_end", e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Timezone</Label>
                <Input value={form.timezone} onChange={(e) => set("timezone", e.target.value)} />
              </div>
            </div>
          )}
        </div>

        <Separator />

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <Label className="text-xs">Messages per second</Label>
            <Input type="number" min={1} max={80} value={form.send_rate_per_second}
              onChange={(e) => set("send_rate_per_second", Number(e.target.value))} />
          </div>
          <div className="space-y-1">
            <Label className="text-xs">Max campaign messages per day</Label>
            <Input type="number" min={1} value={form.daily_broadcast_cap}
              onChange={(e) => set("daily_broadcast_cap", Number(e.target.value))} />
          </div>
          <div className="space-y-1">
            <Label className="text-xs">Max marketing messages per customer</Label>
            <div className="flex items-center gap-2">
              <Input type="number" min={0} max={20} value={form.marketing_frequency_cap_count}
                onChange={(e) => set("marketing_frequency_cap_count", Number(e.target.value))} />
              <span className="shrink-0 text-xs text-muted-foreground">every</span>
              <Input type="number" min={1} max={30} value={form.marketing_frequency_cap_days}
                onChange={(e) => set("marketing_frequency_cap_days", Number(e.target.value))} />
              <span className="shrink-0 text-xs text-muted-foreground">days</span>
            </div>
          </div>
          <div className="space-y-1">
            <Label className="text-xs">When a customer replies to a campaign</Label>
            <Select value={form.default_reply_handling} onValueChange={(v) => set("default_reply_handling", v as "AI" | "HUMAN")}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="AI">AI answers</SelectItem>
                <SelectItem value="HUMAN">Hand to my team</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <Separator />

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <Label className="text-xs">Unsubscribe words (comma separated)</Label>
            <Input value={optOut} onChange={(e) => setOptOut(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label className="text-xs">Re-subscribe words</Label>
            <Input value={optIn} onChange={(e) => setOptIn(e.target.value)} />
          </div>
          <div className="space-y-1 sm:col-span-2">
            <Label className="text-xs">Reply sent when someone unsubscribes</Label>
            <Textarea rows={2} value={form.opt_out_confirmation_text}
              onChange={(e) => set("opt_out_confirmation_text", e.target.value)} />
          </div>
          <div className="space-y-1 sm:col-span-2">
            <Label className="text-xs">Test numbers (your own phones, comma separated)</Label>
            <Input placeholder="+91 98765 43210" value={testers} onChange={(e) => setTesters(e.target.value)} />
          </div>
        </div>

        <div className="flex justify-end">
          <Button onClick={submit} disabled={save.isPending}>
            {save.isPending && <Loader2 className="size-4 animate-spin" />} Save
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
