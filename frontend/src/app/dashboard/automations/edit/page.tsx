"use client";

import Link from "next/link";
import { Suspense, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Loader2, Plus, Trash2, UserPlus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { AudienceBuilder } from "@/components/messaging/audience-builder";
import { PRESETS, TRIGGER_LABEL, describeDelay } from "@/components/messaging/automation-presets";
import { MediaPicker } from "@/components/messaging/media-picker";
import { StatusBadge } from "@/components/messaging/status-badge";
import { VariableMappingEditor, defaultMapping } from "@/components/messaging/variable-mapping-editor";
import {
  type AutomationSequence, type AutomationStep, type SequenceInput, type TemplateSnapshot,
  useAutomations, useCustomFields, useDeleteAutomation, useEnrollLeads, useEnrollments, useSaveAutomation,
} from "@/hooks/use-messaging";
import { useLeads } from "@/hooks/use-leads";
import { useMetaTemplates } from "@/hooks/use-meta";
import { formatRelativeTime } from "@/utils/formatters";

const STATUSES = ["NEW", "AI_ENGAGED", "QUALIFYING", "QUALIFIED", "FOLLOW_UP_REQUIRED", "HUMAN_HANDOFF", "CONVERTED", "LOST"];
const UNITS: Record<string, number> = { minutes: 1, hours: 60, days: 24 * 60 };
const pretty = (s: string) => s.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());

export default function AutomationPage() {
  return (
    <Suspense>
      <Loader />
    </Suspense>
  );
}

function Loader() {
  const search = useSearchParams();
  const id = search.get("id") ?? "new";
  const { data, isLoading } = useAutomations();
  if (id === "new") {
    const preset = PRESETS[search.get("preset") ?? "blank"] ?? PRESETS.blank;
    return <Editor initial={structuredClone(preset.seq)} />;
  }
  const seq = data?.find((s) => s.id === id);
  if (isLoading) return <div className="flex items-center gap-2 py-20 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" />Loading…</div>;
  if (!seq) return <p className="py-20 text-sm text-muted-foreground">Sequence not found.</p>;
  return <Editor key={seq.id} existing={seq} initial={toInput(seq)} />;
}

function toInput(s: AutomationSequence): SequenceInput {
  return {
    name: s.name, description: s.description, trigger_type: s.trigger_type, trigger_config: s.trigger_config,
    entry_filter: s.entry_filter, exit_rules: s.exit_rules, ignore_quiet_hours: s.ignore_quiet_hours,
    steps: s.steps.map((st) => ({
      ...st,
      template_name: st.template_snapshot?.name ?? null,
      template_language: st.template_snapshot?.language ?? null,
    })),
  };
}

function Editor({ initial, existing }: { initial: SequenceInput; existing?: AutomationSequence }) {
  const router = useRouter();
  const save = useSaveAutomation();
  const del = useDeleteAutomation();
  const { data: fields = [] } = useCustomFields();
  const [seq, setSeq] = useState<SequenceInput>(initial);
  const cfg = seq.trigger_config as Record<string, unknown>;
  const set = (patch: Partial<SequenceInput>) => setSeq({ ...seq, ...patch });
  const setCfg = (patch: Record<string, unknown>) => set({ trigger_config: { ...cfg, ...patch } });
  const anchor = seq.trigger_type === "MEETING_BOOKED" ? (cfg.anchor as string | undefined) : undefined;
  const setStep = (i: number, patch: Partial<AutomationStep>) =>
    set({ steps: seq.steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) });

  const submit = () =>
    save.mutate({ id: existing?.id, body: { ...seq, steps: [...seq.steps].sort((a, b) => a.delay_minutes - b.delay_minutes) } }, {
      onSuccess: (s) => !existing && router.replace(`/dashboard/automations/edit?id=${s.id}`),
    });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="icon" asChild><Link href="/dashboard/automations"><ArrowLeft className="size-4" /></Link></Button>
          <Input className="h-9 w-72 text-lg font-semibold" value={seq.name} onChange={(e) => set({ name: e.target.value })} />
          {existing && <StatusBadge status={existing.is_active ? "ACTIVE" : "PAUSED"} label={existing.is_active ? "On" : "Off"} />}
        </div>
        <div className="flex gap-2">
          {existing && (
            <Button variant="ghost" size="sm" onClick={() => del.mutate(existing.id, { onSuccess: () => router.push("/dashboard/automations") })}>
              <Trash2 className="size-4" />Delete
            </Button>
          )}
          <Button onClick={submit} disabled={save.isPending}>{save.isPending && <Loader2 className="size-4 animate-spin" />}Save</Button>
        </div>
      </div>
      {!existing && <p className="text-sm text-muted-foreground">Saved sequences start switched off. Turn them on from the Follow-ups list.</p>}

      <Card>
        <CardHeader><CardTitle className="text-base">When should it start?</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <Select value={seq.trigger_type} onValueChange={(v) => set({ trigger_type: v as SequenceInput["trigger_type"], trigger_config: v === "NO_REPLY" ? { hours: 24 } : v === "CUSTOM_DATE" ? { field_key: fields.find((f) => f.field_type === "DATE")?.key ?? "", offset_days: 0, send_time: "10:00", yearly: true } : v === "STATUS_CHANGED" ? { to_statuses: ["CONVERTED"] } : {} })}>
            <SelectTrigger className="w-80"><SelectValue /></SelectTrigger>
            <SelectContent>{Object.entries(TRIGGER_LABEL).map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent>
          </Select>
          {seq.trigger_type === "NO_REPLY" && (
            <div className="flex items-center gap-2 text-sm">
              After <Input type="number" className="w-20" min={1} value={Number(cfg.hours ?? 24)} onChange={(e) => setCfg({ hours: Number(e.target.value) })} /> hours without a reply to our last message
            </div>
          )}
          {seq.trigger_type === "MEETING_BOOKED" && (
            <div className="flex items-center gap-2 text-sm">
              Time messages from
              <Select value={anchor ?? "BOOKED_AT"} onValueChange={(v) => setCfg({ anchor: v === "BOOKED_AT" ? undefined : v })}>
                <SelectTrigger className="w-56"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="BOOKED_AT">when it was booked</SelectItem>
                  <SelectItem value="MEETING_START">the meeting start (reminders)</SelectItem>
                </SelectContent>
              </Select>
            </div>
          )}
          {seq.trigger_type === "STATUS_CHANGED" && (
            <div className="flex flex-wrap gap-1.5">
              {STATUSES.map((s) => {
                const list = (cfg.to_statuses as string[]) ?? [];
                const on = list.includes(s);
                return (
                  <Button key={s} size="sm" variant={on ? "secondary" : "outline"} className="h-7 rounded-full text-xs"
                    onClick={() => setCfg({ to_statuses: on ? list.filter((x) => x !== s) : [...list, s] })}>{pretty(s)}</Button>
                );
              })}
            </div>
          )}
          {seq.trigger_type === "CUSTOM_DATE" && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              On
              <Select value={String(cfg.field_key ?? "")} onValueChange={(v) => setCfg({ field_key: v })}>
                <SelectTrigger className="w-44"><SelectValue placeholder="date field" /></SelectTrigger>
                <SelectContent>
                  {fields.filter((f) => f.field_type === "DATE").map((f) => <SelectItem key={f.key} value={f.key}>{f.label}</SelectItem>)}
                </SelectContent>
              </Select>
              <Input type="number" className="w-20" value={Number(cfg.offset_days ?? 0)} onChange={(e) => setCfg({ offset_days: Number(e.target.value) })} />
              days offset, at
              <Input type="time" className="w-28" value={String(cfg.send_time ?? "10:00")} onChange={(e) => setCfg({ send_time: e.target.value })} />
              <span className="flex items-center gap-2">every year <Switch checked={cfg.yearly !== false} onCheckedChange={(v) => setCfg({ yearly: v })} /></span>
              {!fields.some((f) => f.field_type === "DATE") && <p className="w-full text-xs text-muted-foreground">Import a list with a date column (like birthday) first.</p>}
            </div>
          )}
          {seq.trigger_type === "MANUAL" && <p className="text-sm text-muted-foreground">Add leads yourself after saving.</p>}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Messages</CardTitle>
          <CardDescription>
            Free text only reaches people who messaged you in the last 24 hours. After that WhatsApp requires an approved template.
            “Text, or template if needed” picks for you.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {seq.steps.map((st, i) => (
            <StepEditor key={i} index={i} step={st} anchor={anchor} onChange={(p) => setStep(i, p)}
              onRemove={seq.steps.length > 1 ? () => set({ steps: seq.steps.filter((_, j) => j !== i) }) : undefined}
              meeting={seq.trigger_type === "MEETING_BOOKED"} />
          ))}
          {seq.steps.length < 5 && (
            <Button variant="outline" size="sm" onClick={() => set({ steps: [...seq.steps, { delay_minutes: (seq.steps.at(-1)?.delay_minutes ?? 0) + 24 * 60, message_kind: "TEMPLATE", variable_mapping: {}, skip_if_window_closed: true }] })}>
              <Plus className="size-3.5" />Add message
            </Button>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">Who and when to stop</CardTitle></CardHeader>
        <CardContent className="space-y-5">
          <div className="flex items-center justify-between">
            <span className="text-sm">Stop when the customer replies</span>
            <Switch checked={seq.exit_rules.on_reply !== false} onCheckedChange={(v) => set({ exit_rules: { ...seq.exit_rules, on_reply: v } })} />
          </div>
          <div className="flex items-center justify-between">
            <span className="text-sm">Stop when they book a meeting</span>
            <Switch checked={!!seq.exit_rules.on_meeting_booked} onCheckedChange={(v) => set({ exit_rules: { ...seq.exit_rules, on_meeting_booked: v } })} />
          </div>
          <div className="space-y-2">
            <Label className="text-xs">Stop when status becomes</Label>
            <div className="flex flex-wrap gap-1.5">
              {["CONVERTED", "LOST", "SPAM", "HUMAN_HANDOFF"].map((s) => {
                const list = seq.exit_rules.on_statuses ?? [];
                const on = list.includes(s);
                return (
                  <Button key={s} size="sm" variant={on ? "secondary" : "outline"} className="h-7 rounded-full text-xs"
                    onClick={() => set({ exit_rules: { ...seq.exit_rules, on_statuses: on ? list.filter((x) => x !== s) : [...list, s] } })}>{pretty(s)}</Button>
                );
              })}
            </div>
          </div>
          <div className="space-y-2 border-t pt-4">
            <Label className="text-xs">Only for leads matching (optional)</Label>
            <AudienceBuilder value={seq.entry_filter} onChange={(f) => set({ entry_filter: f })} showCount={false} />
          </div>
        </CardContent>
      </Card>

      {existing && <Enrollments seq={existing} />}
    </div>
  );
}

function StepEditor({ index, step, anchor, onChange, onRemove, meeting }: {
  index: number; step: AutomationStep; anchor?: string; meeting: boolean;
  onChange: (p: Partial<AutomationStep>) => void; onRemove?: () => void;
}) {
  const { data: templates = [] } = useMetaTemplates();
  const approved = templates.filter((t) => t.status === "APPROVED");
  const abs = Math.abs(step.delay_minutes);
  const unit = abs && abs % (24 * 60) === 0 ? "days" : abs && abs % 60 === 0 ? "hours" : abs ? "minutes" : "hours";
  const amount = abs / UNITS[unit];
  const before = step.delay_minutes < 0;
  const snap: TemplateSnapshot | null = useMemo(() => {
    const t = approved.find((x) => x.name === step.template_name && (!step.template_language || x.language === step.template_language));
    return t ? { name: t.name, language: t.language, header_format: t.header_format, header_text: t.header_text, body_text: t.body_text, footer_text: t.footer_text } : step.template_snapshot ?? null;
  }, [approved, step.template_name, step.template_language, step.template_snapshot]);
  const setDelay = (a: number, u: string, b: boolean) => onChange({ delay_minutes: Math.round(a * UNITS[u]) * (b ? -1 : 1) });
  const needsMedia = ["IMAGE", "VIDEO", "DOCUMENT"].includes(snap?.header_format ?? "");

  return (
    <div className="space-y-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold">#{index + 1}</span>
        <Input type="number" min={0} className="h-8 w-20" value={amount} onChange={(e) => setDelay(Number(e.target.value), unit, before)} />
        <Select value={unit} onValueChange={(u) => setDelay(amount, u, before)}>
          <SelectTrigger className="h-8 w-28"><SelectValue /></SelectTrigger>
          <SelectContent>{Object.keys(UNITS).map((u) => <SelectItem key={u} value={u}>{u}</SelectItem>)}</SelectContent>
        </Select>
        {anchor === "MEETING_START" ? (
          <Select value={before ? "before" : "after"} onValueChange={(v) => setDelay(amount, unit, v === "before")}>
            <SelectTrigger className="h-8 w-44"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="before">before the meeting</SelectItem><SelectItem value="after">after it starts</SelectItem></SelectContent>
          </Select>
        ) : <span className="text-muted-foreground">after the trigger</span>}
        <span className="text-xs text-muted-foreground">({describeDelay(step.delay_minutes, anchor)})</span>
        {onRemove && <Button variant="ghost" size="icon" className="ml-auto size-8" onClick={onRemove}><X className="size-4" /></Button>}
      </div>
      <Select value={step.message_kind} onValueChange={(v) => onChange({ message_kind: v as AutomationStep["message_kind"] })}>
        <SelectTrigger className="w-72"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="TEXT_OR_TEMPLATE">Text, or template if needed</SelectItem>
          <SelectItem value="TEMPLATE">Template</SelectItem>
          <SelectItem value="TEXT">Text only (skip if window closed)</SelectItem>
        </SelectContent>
      </Select>
      {step.message_kind !== "TEMPLATE" && (
        <div className="space-y-1">
          <Textarea rows={2} value={step.text_body ?? ""} onChange={(e) => onChange({ text_body: e.target.value })}
            placeholder="Hi {{first_name}}, …" />
          <p className="text-xs text-muted-foreground">
            Use {"{{first_name}}"}, {"{{name}}"}, {"{{business_name}}"}{meeting ? ", {{meeting_time}}, {{meeting_link}}" : ""} or any custom field like {"{{fav_dish}}"}.
          </p>
        </div>
      )}
      {step.message_kind !== "TEXT" && (
        <div className="space-y-3">
          <Select value={step.template_name ? `${step.template_name}|${step.template_language ?? ""}` : undefined}
            onValueChange={(v) => {
              const [name, language] = v.split("|");
              const t = approved.find((x) => x.name === name && x.language === language);
              onChange({ template_name: name, template_language: language, variable_mapping: defaultMapping(t ? { name, language, header_format: t.header_format, header_text: t.header_text, body_text: t.body_text } : null) });
            }}>
            <SelectTrigger className="w-80"><SelectValue placeholder={step.message_kind === "TEMPLATE" ? "Choose a template" : "Template if the 24h window is closed"} /></SelectTrigger>
            <SelectContent>{approved.map((t) => <SelectItem key={`${t.name}|${t.language}`} value={`${t.name}|${t.language}`}>{t.name} · {t.language}</SelectItem>)}</SelectContent>
          </Select>
          {snap && <VariableMappingEditor template={snap} value={step.variable_mapping} onChange={(m) => onChange({ variable_mapping: m })} meetingVars={meeting} />}
          {needsMedia && <MediaPicker kind={snap!.header_format as "IMAGE" | "VIDEO" | "DOCUMENT"} value={step.header_media?.asset_id} onChange={(id) => onChange({ header_media: { asset_id: id } })} />}
        </div>
      )}
    </div>
  );
}

function Enrollments({ seq }: { seq: AutomationSequence }) {
  const { data = [] } = useEnrollments(seq.id);
  const [open, setOpen] = useState(false);
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle className="text-base">People in this sequence</CardTitle>
        <Button size="sm" variant="outline" disabled={!seq.is_active} onClick={() => setOpen(true)}><UserPlus className="size-4" />Add leads</Button>
      </CardHeader>
      <CardContent className="p-0">
        <Table>
          <TableHeader><TableRow><TableHead>Lead</TableHead><TableHead>Status</TableHead><TableHead>Next message</TableHead></TableRow></TableHeader>
          <TableBody>
            {data.map((e) => (
              <TableRow key={e.id}>
                <TableCell><p className="font-medium">{e.lead_name ?? "—"}</p><p className="text-xs text-muted-foreground">+{e.phone}</p></TableCell>
                <TableCell>
                  <StatusBadge status={e.status === "CANCELLED" ? "PAUSED" : e.status === "ACTIVE" ? "SENDING" : e.status} label={e.status === "CANCELLED" ? `Stopped: ${pretty(e.cancel_reason ?? "")}` : pretty(e.status)} />
                  {e.last_error && <p className="text-xs text-destructive">{e.last_error}</p>}
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {e.status === "ACTIVE" && e.next_run_at ? `#${e.current_position} ${new Date(e.next_run_at).toLocaleString()}` : formatRelativeTime(e.created_at)}
                </TableCell>
              </TableRow>
            ))}
            {!data.length && <TableRow><TableCell colSpan={3} className="py-8 text-center text-sm text-muted-foreground">No one yet.</TableCell></TableRow>}
          </TableBody>
        </Table>
      </CardContent>
      <EnrollDialog open={open} onOpenChange={setOpen} seqId={seq.id} />
    </Card>
  );
}

function EnrollDialog({ open, onOpenChange, seqId }: { open: boolean; onOpenChange: (o: boolean) => void; seqId: string }) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const { data: leads = [] } = useLeads({ limit: 100, search: q || undefined });
  const enroll = useEnrollLeads();
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle>Add leads</DialogTitle></DialogHeader>
        <Input placeholder="Search name or number" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="max-h-72 space-y-1 overflow-auto">
          {leads.filter((l) => l.whatsapp_phone).map((l) => (
            <label key={l.id} className="flex cursor-pointer items-center gap-3 rounded-md px-2 py-1.5 text-sm hover:bg-muted">
              <input type="checkbox" className="accent-primary" checked={picked.includes(l.id)}
                onChange={(e) => setPicked(e.target.checked ? [...picked, l.id] : picked.filter((x) => x !== l.id))} />
              <span className="flex-1">{l.name ?? "—"}</span>
              <span className="text-xs text-muted-foreground">+{l.whatsapp_phone}</span>
            </label>
          ))}
        </div>
        <DialogFooter>
          <Button disabled={!picked.length || enroll.isPending}
            onClick={() => enroll.mutate({ id: seqId, lead_ids: picked }, { onSuccess: () => { setPicked([]); onOpenChange(false); } })}>
            Add {picked.length || ""}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
