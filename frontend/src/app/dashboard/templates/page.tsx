"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  FileText,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
  XCircle,
} from "lucide-react";
import {
  useCreateMetaTemplate,
  useDeleteMetaTemplate,
  useMetaStatus,
  useMetaTemplates,
} from "@/hooks/use-meta";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";

const STATUS_BADGE_MAP: Record<string, string> = {
  APPROVED: "bg-emerald-500/15 text-emerald-600 border-emerald-500/30 dark:text-emerald-300",
  PENDING: "bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300",
  IN_APPEAL: "bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300",
  REJECTED: "bg-rose-500/15 text-rose-700 border-rose-500/30 dark:text-rose-300",
  PAUSED: "bg-slate-500/15 text-slate-600 border-slate-500/30 dark:text-slate-300",
};

export default function TemplatesPage() {
  const { data: metaStatus, isLoading: loadingMeta } = useMetaStatus();
  const {
    data: templates,
    isLoading: loadingTemplates,
    isFetching,
    refetch,
  } = useMetaTemplates();
  const createTemplate = useCreateMetaTemplate();
  const deleteTemplate = useDeleteMetaTemplate();

  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [openCreate, setOpenCreate] = useState(false);

  // Create form state
  const [name, setName] = useState("");
  const [category, setCategory] = useState("UTILITY");
  const [language, setLanguage] = useState("en_US");
  const [headerText, setHeaderText] = useState("");
  const [bodyText, setBodyText] = useState("");
  const [footerText, setFooterText] = useState("");
  const [examples, setExamples] = useState<string[]>([]);
  const [buttonType, setButtonType] = useState<"NONE" | "QUICK_REPLY" | "URL">("NONE");
  const [buttonText, setButtonText] = useState("");
  const [buttonUrl, setButtonUrl] = useState("");

  const detectedVars = useMemo(() => {
    const matches = bodyText.match(/\{\{(\d+)\}\}/g) ?? [];
    const nums = Array.from(
      new Set(matches.map((m) => parseInt(m.replace(/\D/g, ""), 10)))
    ).sort((a, b) => a - b);
    return nums;
  }, [bodyText]);

  const filteredTemplates = useMemo(() => {
    const list = templates ?? [];
    if (statusFilter === "ALL") return list;
    return list.filter((t) => t.status.toUpperCase() === statusFilter);
  }, [templates, statusFilter]);

  const previewBody = useMemo(() => {
    let text = bodyText || "Your message body will appear here...";
    detectedVars.forEach((num, idx) => {
      const val = examples[idx]?.trim() || `Sample ${num}`;
      text = text.replaceAll(`{{${num}}}`, val);
    });
    return text;
  }, [bodyText, detectedVars, examples]);

  const resetForm = () => {
    setName("");
    setCategory("UTILITY");
    setLanguage("en_US");
    setHeaderText("");
    setBodyText("");
    setFooterText("");
    setExamples([]);
    setButtonType("NONE");
    setButtonText("");
    setButtonUrl("");
  };

  const handleInsertVariable = () => {
    const nextIdx =
      detectedVars.length > 0 ? Math.max(...detectedVars) + 1 : 1;
    setBodyText((prev) => `${prev}${prev && !prev.endsWith(" ") ? " " : ""}{{${nextIdx}}}`);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const buttons =
      buttonType !== "NONE" && buttonText.trim()
        ? [
            {
              type: buttonType,
              text: buttonText.trim(),
              url: buttonType === "URL" ? buttonUrl.trim() : undefined,
            },
          ]
        : undefined;

    await createTemplate.mutateAsync({
      name: name.trim(),
      category,
      language,
      header_text: headerText.trim() || undefined,
      body_text: bodyText.trim(),
      footer_text: footerText.trim() || undefined,
      body_examples: detectedVars.map(
        (num, idx) => examples[idx]?.trim() || `Sample ${num}`
      ),
      buttons,
    });
    resetForm();
    setOpenCreate(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <FileText className="h-6 w-6 text-primary" />
            WhatsApp Templates
          </h1>
          <p className="text-sm text-muted-foreground">
            Create message templates, submit them to Meta for approval, and use
            approved templates in Live Inbox.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={isFetching || !metaStatus?.connected}
            onClick={() => void refetch()}
          >
            <RefreshCw
              className={`mr-1.5 h-3.5 w-3.5 ${isFetching ? "animate-spin" : ""}`}
            />
            Sync from Meta
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={!metaStatus?.connected}
            onClick={() => setOpenCreate(true)}
          >
            <Plus className="mr-1.5 h-4 w-4" />
            Create Template
          </Button>
        </div>
      </div>

      {loadingMeta ? (
        <Skeleton className="h-40 w-full" />
      ) : !metaStatus?.connected ? (
        <Card>
          <CardContent className="py-12 text-center space-y-3">
            <AlertCircle className="h-8 w-8 text-muted-foreground mx-auto" />
            <p className="text-sm font-medium">
              Connect your Meta WhatsApp Business account first
            </p>
            <p className="text-xs text-muted-foreground max-w-md mx-auto">
              Sign in with Meta in Settings → Integrations so LeadFlow can
              sync and submit WhatsApp templates directly to your WABA.
            </p>
            <Link
              href="/dashboard/settings?tab=integrations"
              className={buttonVariants({ size: "sm" })}
            >
              Go to Integrations
            </Link>
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Filter Tabs */}
          <div className="flex flex-wrap gap-2">
            {["ALL", "APPROVED", "PENDING", "REJECTED"].map((st) => (
              <Button
                key={st}
                type="button"
                size="sm"
                variant={statusFilter === st ? "default" : "outline"}
                onClick={() => setStatusFilter(st)}
              >
                {st}
              </Button>
            ))}
          </div>

          {loadingTemplates ? (
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              <Skeleton className="h-44" />
              <Skeleton className="h-44" />
              <Skeleton className="h-44" />
            </div>
          ) : filteredTemplates.length === 0 ? (
            <Card>
              <CardContent className="py-12 text-center text-sm text-muted-foreground">
                No {statusFilter !== "ALL" ? statusFilter.toLowerCase() : ""}{" "}
                templates found on your Meta account. Click{" "}
                <span className="font-medium text-foreground">
                  Create Template
                </span>{" "}
                to submit one for approval.
              </CardContent>
            </Card>
          ) : (
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {filteredTemplates.map((tpl) => {
                const badgeClass =
                  STATUS_BADGE_MAP[tpl.status.toUpperCase()] ??
                  "bg-slate-500/15 text-slate-600 border-slate-500/30";
                return (
                  <Card key={`${tpl.id}-${tpl.name}`} className="flex flex-col justify-between overflow-hidden">
                    <CardHeader className="pb-2">
                      <div className="flex items-start justify-between gap-3 min-w-0">
                        <div className="min-w-0 flex-1">
                          <CardTitle
                            className="text-sm font-mono truncate"
                            title={tpl.name}
                          >
                            {tpl.name}
                          </CardTitle>
                          <CardDescription className="text-xs mt-0.5 truncate">
                            {tpl.category} • {tpl.language}
                          </CardDescription>
                        </div>
                        <Badge variant="outline" className={`shrink-0 ${badgeClass}`}>
                          {tpl.status === "APPROVED" && (
                            <CheckCircle2 className="mr-1 h-3 w-3" />
                          )}
                          {tpl.status === "PENDING" && (
                            <Clock className="mr-1 h-3 w-3" />
                          )}
                          {tpl.status === "REJECTED" && (
                            <XCircle className="mr-1 h-3 w-3" />
                          )}
                          {tpl.status}
                        </Badge>
                      </div>
                    </CardHeader>
                    <CardContent className="space-y-3 flex-1 flex flex-col justify-between">
                      <div className="rounded-lg border bg-muted/30 p-3 text-xs space-y-1.5">
                        {tpl.header_text && (
                          <p className="font-semibold text-foreground">
                            {tpl.header_text}
                          </p>
                        )}
                        <p className="whitespace-pre-wrap text-foreground/90">
                          {tpl.body_text}
                        </p>
                        {tpl.footer_text && (
                          <p className="text-[11px] text-muted-foreground pt-1">
                            {tpl.footer_text}
                          </p>
                        )}
                      </div>

                      {tpl.rejected_reason && tpl.rejected_reason !== "NONE" && (
                        <p className="text-[11px] text-rose-500 bg-rose-500/10 rounded px-2 py-1">
                          Rejected: {tpl.rejected_reason}
                        </p>
                      )}

                      <div className="flex items-center justify-between pt-1">
                        <span className="text-[11px] text-muted-foreground">
                          {tpl.variable_count} variable(s)
                        </span>
                        <Button
                          type="button"
                          size="icon"
                          variant="ghost"
                          className="h-7 w-7 text-muted-foreground hover:text-destructive"
                          title="Delete template"
                          disabled={deleteTemplate.isPending}
                          onClick={() => void deleteTemplate.mutateAsync(tpl.name)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}
        </>
      )}

      {/* Create & Submit Template Dialog */}
      <Dialog open={openCreate} onOpenChange={setOpenCreate}>
        <DialogContent className="sm:max-w-4xl w-[95vw] max-h-[90vh] flex flex-col p-0 overflow-hidden">
          <DialogHeader className="px-6 pt-6 pb-4 border-b shrink-0">
            <DialogTitle>Create &amp; Submit Meta Template</DialogTitle>
            <DialogDescription>
              Submit a new WhatsApp template directly to Meta for approval.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleCreate} className="flex flex-col flex-1 min-h-0">
            <div className="flex-1 min-h-0 overflow-y-auto px-6 py-4">
              <div className="grid gap-6 lg:grid-cols-12">
              <div className="lg:col-span-7 space-y-3">
                <div className="space-y-1.5">
                  <Label className="text-xs">Template Name *</Label>
                  <Input
                    value={name}
                    onChange={(e) =>
                      setName(
                        e.target.value
                          .toLowerCase()
                          .replace(/\s+/g, "_")
                          .replace(/[^a-z0-9_]/g, "")
                      )
                    }
                    placeholder="e.g. meeting_reminder"
                    required
                  />
                </div>

                <div className="grid gap-3 grid-cols-2">
                  <div className="space-y-1.5">
                    <Label className="text-xs">Category *</Label>
                    <select
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="h-9 w-full rounded-md border bg-background px-3 text-sm"
                    >
                      <option value="UTILITY">UTILITY</option>
                      <option value="MARKETING">MARKETING</option>
                      <option value="AUTHENTICATION">AUTHENTICATION</option>
                    </select>
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs">Language *</Label>
                    <select
                      value={language}
                      onChange={(e) => setLanguage(e.target.value)}
                      className="h-9 w-full rounded-md border bg-background px-3 text-sm"
                    >
                      <option value="en_US">English (en_US)</option>
                      <option value="en">English (en)</option>
                      <option value="hi">Hindi (hi)</option>
                    </select>
                  </div>
                </div>

                <div className="space-y-1.5">
                  <Label className="text-xs">Header (Optional)</Label>
                  <Input
                    value={headerText}
                    onChange={(e) => setHeaderText(e.target.value)}
                    placeholder="e.g. Meeting Confirmation"
                    maxLength={60}
                  />
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <Label className="text-xs">Body Text *</Label>
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      onClick={handleInsertVariable}
                    >
                      + Insert Variable
                    </Button>
                  </div>
                  <Textarea
                    rows={4}
                    value={bodyText}
                    onChange={(e) => setBodyText(e.target.value)}
                    placeholder="Hi {{1}}, your consultation is scheduled for {{2}}."
                    required
                  />
                </div>

                {detectedVars.length > 0 && (
                  <div className="space-y-2 rounded-lg border bg-muted/20 p-3">
                    <Label className="text-xs">
                      Sample Values (Required by Meta for Review)
                    </Label>
                    <div className="grid gap-2 sm:grid-cols-2">
                      {detectedVars.map((num, idx) => (
                        <Input
                          key={num}
                          value={examples[idx] ?? ""}
                          onChange={(e) => {
                            const next = [...examples];
                            next[idx] = e.target.value;
                            setExamples(next);
                          }}
                          placeholder={`Example for {{${num}}}`}
                          className="h-8 text-xs"
                        />
                      ))}
                    </div>
                  </div>
                )}

                <div className="space-y-1.5">
                  <Label className="text-xs">Footer (Optional)</Label>
                  <Input
                    value={footerText}
                    onChange={(e) => setFooterText(e.target.value)}
                    placeholder="e.g. Reply STOP to opt out"
                    maxLength={60}
                  />
                </div>

                <div className="grid gap-2 sm:grid-cols-3">
                  <div className="space-y-1">
                    <Label className="text-xs">Button</Label>
                    <select
                      value={buttonType}
                      onChange={(e) =>
                        setButtonType(e.target.value as "NONE" | "QUICK_REPLY" | "URL")
                      }
                      className="h-8 w-full rounded-md border bg-background px-2 text-xs"
                    >
                      <option value="NONE">None</option>
                      <option value="QUICK_REPLY">Quick Reply</option>
                      <option value="URL">Website URL</option>
                    </select>
                  </div>
                  {buttonType !== "NONE" && (
                    <div className="space-y-1">
                      <Label className="text-xs">Button Label</Label>
                      <Input
                        value={buttonText}
                        onChange={(e) => setButtonText(e.target.value)}
                        placeholder="e.g. Book Now"
                        className="h-8 text-xs"
                        maxLength={25}
                      />
                    </div>
                  )}
                  {buttonType === "URL" && (
                    <div className="space-y-1">
                      <Label className="text-xs">URL</Label>
                      <Input
                        value={buttonUrl}
                        onChange={(e) => setButtonUrl(e.target.value)}
                        placeholder="https://..."
                        className="h-8 text-xs"
                      />
                    </div>
                  )}
                </div>
              </div>

              {/* Live Preview */}
              <div className="lg:col-span-5 space-y-2 lg:sticky lg:top-0 self-start">
                <Label className="text-xs">WhatsApp Preview</Label>
                <div className="rounded-xl border bg-muted/30 p-4 space-y-2">
                  <div className="rounded-lg bg-card border p-3 text-xs space-y-1.5 shadow-sm">
                    {headerText && (
                      <p className="font-semibold text-sm">{headerText}</p>
                    )}
                    <p className="whitespace-pre-wrap leading-relaxed">
                      {previewBody}
                    </p>
                    {footerText && (
                      <p className="text-[11px] text-muted-foreground pt-1">
                        {footerText}
                      </p>
                    )}
                    {buttonType !== "NONE" && buttonText && (
                      <div className="pt-2 border-t text-center font-medium text-primary">
                        {buttonText}
                      </div>
                    )}
                  </div>
                </div>
              </div>
              </div>
            </div>

            <DialogFooter className="m-0 px-6 py-4 border-t bg-background shrink-0">
              <Button
                type="button"
                variant="outline"
                onClick={() => setOpenCreate(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={createTemplate.isPending || !name || !bodyText}>
                {createTemplate.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                Submit to Meta
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
