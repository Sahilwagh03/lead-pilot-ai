"use client";

import Link from "next/link";
import { Suspense, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft, CalendarClock, Copy, Download, Loader2, Pause, Play, Send, Sparkles, Trash2, Wand2, XCircle,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { AudienceBuilder } from "@/components/messaging/audience-builder";
import { MediaPicker } from "@/components/messaging/media-picker";
import { StatusBadge } from "@/components/messaging/status-badge";
import { VariableMappingEditor, defaultMapping, fillPreview } from "@/components/messaging/variable-mapping-editor";
import {
  type AudienceFilter, type Broadcast, type TemplateSnapshot, type VariableMapping,
  useAudiencePreview, useBroadcast, useBroadcastAction, useBroadcastAssistant, useBroadcastPreview,
  useBroadcastRecipients, useLaunchBroadcast, useTestBroadcast, useUpdateBroadcast,
} from "@/hooks/use-messaging";
import { useMetaTemplates } from "@/hooks/use-meta";
import { apiClient } from "@/lib/axios";
import { formatRelativeTime } from "@/utils/formatters";

export default function BroadcastPage() {
  return (
    <Suspense>
      <BroadcastLoader />
    </Suspense>
  );
}

function BroadcastLoader() {
  const id = useSearchParams().get("id") ?? "";
  const { data: b, isLoading } = useBroadcast(id);
  if (isLoading || !b) {
    return <div className="flex items-center gap-2 py-20 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" />Loading…</div>;
  }
  return b.status === "DRAFT" ? <DraftEditor key={b.id} campaign={b} /> : <Results campaign={b} />;
}

function Header({ campaign, children }: { campaign: Broadcast; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="icon" asChild><Link href="/dashboard/broadcasts"><ArrowLeft className="size-4" /></Link></Button>
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">{campaign.name}</h1>
            <StatusBadge status={campaign.status} />
          </div>
          {campaign.paused_reason && <p className="text-sm text-amber-600">{campaign.paused_reason}</p>}
        </div>
      </div>
      <div className="flex gap-2">{children}</div>
    </div>
  );
}

// ── Draft editor ─────────────────────────────────────────────────────────────

function DraftEditor({ campaign }: { campaign: Broadcast }) {
  const router = useRouter();
  const update = useUpdateBroadcast();
  const action = useBroadcastAction();
  const assistant = useBroadcastAssistant();
  const test = useTestBroadcast();
  const { data: templates = [], isLoading: loadingTemplates, error: templatesError } = useMetaTemplates();
  const approved = templates.filter((t) => t.status === "APPROVED");

  const [name, setName] = useState(campaign.name);
  const [audience, setAudience] = useState<AudienceFilter>(campaign.audience_filter ?? {});
  const [template, setTemplate] = useState<TemplateSnapshot | null>(campaign.template_snapshot);
  const [mapping, setMapping] = useState<VariableMapping>(campaign.variable_mapping ?? {});
  const [mediaId, setMediaId] = useState<string | undefined>(campaign.header_media?.asset_id);
  const [reply, setReply] = useState(campaign.reply_handling);
  const [ignoreQuiet, setIgnoreQuiet] = useState(campaign.ignore_quiet_hours);
  const [goal, setGoal] = useState("");
  const [aiNote, setAiNote] = useState<{ text: string; time?: string | null; draft?: string | null } | null>(null);
  const [launchOpen, setLaunchOpen] = useState(false);
  const [testPhone, setTestPhone] = useState("");
  const [version, setVersion] = useState(0);
  const { data: summary } = useAudiencePreview(audience);
  const { data: preview } = useBroadcastPreview(campaign.id, String(version));

  const needsMedia = ["IMAGE", "VIDEO", "DOCUMENT"].includes(template?.header_format ?? "");
  const body = useMemo(
    () => ({
      name,
      audience_filter: audience,
      variable_mapping: mapping,
      header_media: needsMedia && mediaId ? { asset_id: mediaId } : {},
      reply_handling: reply,
      ignore_quiet_hours: ignoreQuiet,
      ...(template && template.name !== campaign.template_snapshot?.name
        ? { template_name: template.name, template_language: template.language }
        : {}),
    }),
    [name, audience, mapping, mediaId, needsMedia, reply, ignoreQuiet, template, campaign.template_snapshot?.name]
  );

  const save = async () => {
    await update.mutateAsync({ id: campaign.id, ...body });
    setVersion((v) => v + 1);
  };

  const pickTemplate = (key: string) => {
    const t = approved.find((x) => `${x.name}|${x.language}` === key);
    if (!t) return;
    const snap: TemplateSnapshot = { name: t.name, language: t.language, category: t.category, header_format: t.header_format, header_text: t.header_text, body_text: t.body_text, footer_text: t.footer_text };
    setTemplate(snap);
    setMapping(defaultMapping(snap));
  };

  const runAssistant = () =>
    assistant.mutate({ goal }, {
      onSuccess: (r) => {
        setName(r.name);
        setAudience(r.audience_filter);
        const t = r.template && approved.find((x) => x.name === r.template!.name && x.language === r.template!.language);
        if (t) {
          setTemplate({ name: t.name, language: t.language, category: t.category, header_format: t.header_format, header_text: t.header_text, body_text: t.body_text, footer_text: t.footer_text });
          setMapping(r.variable_mapping);
        }
        setAiNote({ text: r.explanation, time: r.send_time_suggestion, draft: r.template_draft });
      },
    });

  return (
    <div className="space-y-6">
      <Header campaign={campaign}>
        <Button variant="ghost" size="sm" onClick={() => action.mutate({ id: campaign.id, action: "delete" }, { onSuccess: () => router.push("/dashboard/broadcasts") })}>
          <Trash2 className="size-4" /> Delete
        </Button>
        <Button variant="outline" size="sm" onClick={save} disabled={update.isPending}>Save draft</Button>
        <Button size="sm" disabled={!template || (needsMedia && !mediaId)} onClick={async () => { await save(); setLaunchOpen(true); }}>
          <Send className="size-4" /> Review &amp; send
        </Button>
      </Header>

      <Card className="border-primary/30 bg-primary/5">
        <CardContent className="space-y-3 pt-6">
          <Label className="flex items-center gap-2"><Wand2 className="size-4 text-primary" />Describe your campaign and AI will set it up</Label>
          <div className="flex gap-2">
            <Input value={goal} onChange={(e) => setGoal(e.target.value)}
              placeholder="e.g. 20% off this weekend for VIP customers who love biryani" />
            <Button onClick={runAssistant} disabled={goal.length < 5 || assistant.isPending}>
              {assistant.isPending ? <Loader2 className="size-4 animate-spin" /> : <Sparkles className="size-4" />} Suggest
            </Button>
          </div>
          {aiNote && (
            <div className="space-y-1 text-sm">
              <p>{aiNote.text}</p>
              {aiNote.time && <p className="text-muted-foreground">Best time: {aiNote.time}</p>}
              {aiNote.draft && (
                <p className="text-muted-foreground">
                  No approved template fits. Suggested text to submit in{" "}
                  <Link href="/dashboard/templates" className="underline">Templates</Link>: “{aiNote.draft}”
                </p>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">1. Name</CardTitle></CardHeader>
        <CardContent><Input value={name} onChange={(e) => setName(e.target.value)} /></CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">2. Who gets it</CardTitle>
          <CardDescription>Unsubscribed customers and people without consent are always left out.</CardDescription>
        </CardHeader>
        <CardContent><AudienceBuilder value={audience} onChange={setAudience} /></CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">3. Message</CardTitle>
          <CardDescription>Campaigns must use a template approved by WhatsApp.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          {loadingTemplates ? (
            <p className="text-sm text-muted-foreground">Loading templates…</p>
          ) : templatesError ? (
            <p className="text-sm text-destructive">Couldn&apos;t load templates. Check your WhatsApp connection in Settings.</p>
          ) : !approved.length ? (
            <p className="text-sm text-muted-foreground">No approved templates yet. <Link className="underline" href="/dashboard/templates">Create one</Link>; approval usually takes a few minutes.</p>
          ) : (
            <Select value={template ? `${template.name}|${template.language}` : undefined} onValueChange={pickTemplate}>
              <SelectTrigger><SelectValue placeholder="Choose a template" /></SelectTrigger>
              <SelectContent>
                {approved.map((t) => (
                  <SelectItem key={`${t.name}|${t.language}`} value={`${t.name}|${t.language}`}>
                    {t.name} · {t.language} · {t.category.toLowerCase()}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          {template && (
            <div className="grid gap-5 md:grid-cols-2">
              <div className="space-y-5">
                {needsMedia && (
                  <div className="space-y-2">
                    <Label className="text-xs">Header {template.header_format?.toLowerCase()}</Label>
                    <MediaPicker kind={template.header_format as "IMAGE" | "VIDEO" | "DOCUMENT"} value={mediaId} onChange={setMediaId} />
                  </div>
                )}
                <div className="space-y-2">
                  <Label className="text-xs">Fill in the blanks</Label>
                  <VariableMappingEditor template={template} value={mapping} onChange={setMapping} />
                </div>
              </div>
              <div className="space-y-2">
                <Label className="text-xs">Preview</Label>
                <div className="whitespace-pre-wrap rounded-xl rounded-tl-none bg-emerald-50 p-3 text-sm text-emerald-950 shadow-sm dark:bg-emerald-950/40 dark:text-emerald-50">
                  {preview?.previews?.[0]?.text && version > 0 ? preview.previews[0].text : fillPreview(template, mapping)}
                </div>
                {version > 0 && (preview?.missing_count ?? 0) > 0 && (
                  <p className="text-xs text-amber-600">{preview!.missing_count} people are missing a value and have no fallback; they&apos;ll be skipped.</p>
                )}
                <div className="flex gap-2 pt-2">
                  <Input placeholder="Your number for a test" value={testPhone} onChange={(e) => setTestPhone(e.target.value)} />
                  <Button variant="outline" disabled={test.isPending} onClick={async () => {
                    await save();
                    test.mutate({ id: campaign.id, phones: testPhone ? [testPhone] : [] }, {
                      onSuccess: (r) => r.results.filter((x) => !x.ok).forEach((x) => toast.error(`${x.phone}: ${x.error}`)),
                    });
                  }}>
                    {test.isPending ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />} Test
                  </Button>
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">4. Settings</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium">When customers reply</p>
              <p className="text-xs text-muted-foreground">AI can answer questions and book meetings, or your team takes over.</p>
            </div>
            <Select value={reply} onValueChange={(v) => setReply(v as "AI" | "HUMAN")}>
              <SelectTrigger className="w-44"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="AI">AI answers</SelectItem>
                <SelectItem value="HUMAN">Hand to my team</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium">Send during quiet hours</p>
              <p className="text-xs text-muted-foreground">Only matters if quiet hours are on in Settings → Messaging.</p>
            </div>
            <Switch checked={ignoreQuiet} onCheckedChange={setIgnoreQuiet} />
          </div>
        </CardContent>
      </Card>

      {launchOpen && <LaunchDialog open={launchOpen} onOpenChange={setLaunchOpen} campaign={campaign} sendable={summary?.sendable ?? 0} />}
    </div>
  );
}

function LaunchDialog({ open, onOpenChange, campaign, sendable }: { open: boolean; onOpenChange: (o: boolean) => void; campaign: Broadcast; sendable: number }) {
  const launch = useLaunchBroadcast();
  const [when, setWhen] = useState<"now" | "later">("now");
  const [at, setAt] = useState("");
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Send “{campaign.name}”?</DialogTitle>
          <DialogDescription>
            {sendable} customer{sendable === 1 ? "" : "s"} will receive this WhatsApp message. Each message is billed by Meta as a {campaign.template_snapshot?.category?.toLowerCase() ?? "template"} conversation.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <Tabs value={when} onValueChange={(v) => setWhen(v as "now" | "later")}>
            <TabsList className="w-full">
              <TabsTrigger value="now" className="flex-1"><Send className="size-4" />Send now</TabsTrigger>
              <TabsTrigger value="later" className="flex-1"><CalendarClock className="size-4" />Schedule</TabsTrigger>
            </TabsList>
          </Tabs>
          {when === "later" && <Input type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} />}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button disabled={!sendable || launch.isPending || (when === "later" && !at)}
            onClick={() => launch.mutate({ id: campaign.id, confirm_count: sendable, scheduled_at: when === "later" ? new Date(at).toISOString() : null }, { onSuccess: () => onOpenChange(false) })}>
            {launch.isPending && <Loader2 className="size-4 animate-spin" />}
            {when === "now" ? `Send to ${sendable}` : "Schedule"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ── Results ──────────────────────────────────────────────────────────────────

const FILTERS: Array<[string, string]> = [["", "All"], ["READ", "Read"], ["DELIVERED", "Delivered"], ["SENT", "Sent"], ["REPLIED", "Replied"], ["FAILED", "Failed"], ["SKIPPED", "Skipped"], ["PENDING", "Waiting"]];
const REASONS: Record<string, string> = { OPTED_OUT: "Unsubscribed", NO_CONSENT: "No consent", FREQUENCY_CAP: "Messaged recently", MISSING_VARIABLES: "Missing details", DELETED: "Lead deleted" };

function Results({ campaign: b }: { campaign: Broadcast }) {
  const router = useRouter();
  const action = useBroadcastAction();
  const [filter, setFilter] = useState("");
  const { data: rec } = useBroadcastRecipients(b.id, filter || null);
  const sendable = b.total_recipients - b.skipped_count;
  const done = b.sent_count + b.failed_count;
  const stats: Array<[string, number, string?]> = [
    ["Sent", b.sent_count, sendable ? `of ${sendable}` : undefined],
    ["Delivered", b.delivered_count, b.sent_count ? `${Math.round((b.delivered_count / b.sent_count) * 100)}%` : undefined],
    ["Read", b.read_count, b.sent_count ? `${Math.round((b.read_count / b.sent_count) * 100)}%` : undefined],
    ["Replied", b.replied_count, b.sent_count ? `${Math.round((b.replied_count / b.sent_count) * 100)}%` : undefined],
    ["Failed", b.failed_count],
    ["Skipped", b.skipped_count],
  ];
  const exportCsv = async () => {
    const res = await apiClient.get(`/broadcasts/${b.id}/recipients`, { params: { format: "csv" }, responseType: "blob" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(res.data);
    a.download = `${b.name}.csv`;
    a.click();
  };

  return (
    <div className="space-y-6">
      <Header campaign={b}>
        {(b.status === "SENDING" || b.status === "SCHEDULED") && (
          <Button variant="outline" size="sm" onClick={() => action.mutate({ id: b.id, action: "pause" })}><Pause className="size-4" />Pause</Button>
        )}
        {b.status === "PAUSED" && (
          <Button size="sm" onClick={() => action.mutate({ id: b.id, action: "resume" })}><Play className="size-4" />Resume</Button>
        )}
        {["SENDING", "SCHEDULED", "PAUSED"].includes(b.status) && (
          <Button variant="ghost" size="sm" onClick={() => action.mutate({ id: b.id, action: "cancel" })}><XCircle className="size-4" />Stop</Button>
        )}
        <Button variant="outline" size="sm" onClick={() => action.mutate({ id: b.id, action: "duplicate" }, { onSuccess: (c) => c && router.push(`/dashboard/broadcasts/view?id=${c.id}`) })}>
          <Copy className="size-4" />Duplicate
        </Button>
        <Button variant="outline" size="sm" onClick={exportCsv}><Download className="size-4" />CSV</Button>
      </Header>

      {b.status === "SCHEDULED" && b.scheduled_at && (
        <p className="text-sm text-muted-foreground">Scheduled for {new Date(b.scheduled_at).toLocaleString()}.</p>
      )}
      {b.status === "SENDING" && sendable > 0 && (
        <div className="space-y-1">
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div className="bg-brand-gradient h-full transition-all" style={{ width: `${Math.min(100, (done / sendable) * 100)}%` }} />
          </div>
          <p className="text-xs text-muted-foreground">Sending… {done} of {sendable}</p>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {stats.map(([label, n, sub]) => (
          <Card key={label}><CardContent className="pt-5">
            <p className="text-2xl font-bold tabular-nums">{n}</p>
            <p className="text-xs text-muted-foreground">{label}{sub ? ` · ${sub}` : ""}</p>
          </CardContent></Card>
        ))}
      </div>

      {b.template_snapshot && (
        <Card><CardContent>
          <p className="mb-2 text-xs text-muted-foreground">Message · {b.template_snapshot.name}</p>
          <div className="max-w-md whitespace-pre-wrap rounded-xl rounded-tl-none bg-emerald-50 p-3 text-sm text-emerald-950 dark:bg-emerald-950/40 dark:text-emerald-50">
            {fillPreview(b.template_snapshot, b.variable_mapping)}
          </div>
        </CardContent></Card>
      )}

      <Card>
        <CardHeader className="pb-2">
          <div className="flex flex-wrap gap-1">
            {FILTERS.map(([k, l]) => (
              <Button key={k} size="sm" variant={filter === k ? "secondary" : "ghost"} onClick={() => setFilter(k)}>{l}</Button>
            ))}
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Customer</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Detail</TableHead>
                <TableHead className="text-right">Last update</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(rec?.items ?? []).map((r) => (
                <TableRow key={r.id}>
                  <TableCell>
                    <p className="font-medium">{r.name ?? "—"}</p>
                    <p className="text-xs text-muted-foreground">+{r.phone}</p>
                  </TableCell>
                  <TableCell><StatusBadge status={r.replied_at ? "COMPLETED" : r.status.startsWith("FAILED") ? "FAILED" : r.status} label={r.replied_at ? "Replied" : r.status.replace(/_/g, " ").toLowerCase()} /></TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {r.skip_reason ? REASONS[r.skip_reason] ?? r.skip_reason : r.error_title ?? ""}
                    {r.replied_at && r.conversation_id && <Link className="ml-1 text-primary underline" href={`/dashboard/inbox?conversation=${r.conversation_id}`}>Open chat</Link>}
                  </TableCell>
                  <TableCell className="text-right text-xs text-muted-foreground">{formatRelativeTime(r.replied_at ?? r.read_at ?? r.sent_at)}</TableCell>
                </TableRow>
              ))}
              {!rec?.items?.length && (
                <TableRow><TableCell colSpan={4} className="py-8 text-center text-sm text-muted-foreground">No one here yet.</TableCell></TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}

