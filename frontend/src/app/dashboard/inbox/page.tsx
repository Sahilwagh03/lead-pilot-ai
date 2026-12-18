"use client";

import { useEffect, useRef, useState } from "react";
import {
  Bot,
  FileText,
  Loader2,
  MessageSquare,
  PauseCircle,
  PlayCircle,
  Send,
  User as UserIcon,
  Video,
} from "lucide-react";
import { ScheduleMeetDialog } from "@/components/meetings/schedule-meet-dialog";
import { CONVERSATION_MODE_OPTIONS } from "@/constants";
import {
  useConversationMessages,
  useConversations,
  usePauseAI,
  useResumeAI,
  useSendManualMessage,
} from "@/hooks/use-conversations";
import { useLeads } from "@/hooks/use-leads";
import { useMetaTemplates, type MetaTemplate } from "@/hooks/use-meta";
import {
  formatDateTime,
  formatRelativeTime,
  getStatusColorClass,
} from "@/utils/formatters";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";

export default function LiveInboxPage() {
  const [modeFilter, setModeFilter] = useState("ALL");
  const [channelFilter, setChannelFilter] = useState("ALL");
  const [selectedConvId, setSelectedConvId] = useState<string | null>(() =>
    typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("conversation")
  );
  const [replyText, setReplyText] = useState("");
  const [openMeetDialog, setOpenMeetDialog] = useState(false);
  const [openTemplateDialog, setOpenTemplateDialog] = useState(false);
  const [selectedTpl, setSelectedTpl] = useState<MetaTemplate | null>(null);
  const [tplVars, setTplVars] = useState<string[]>([]);
  const { data: metaTemplates } = useMetaTemplates();
  const approvedTemplates = (metaTemplates ?? []).filter(
    (t) => t.status.toUpperCase() === "APPROVED"
  );

  const { data: rawConversations, isLoading: loadingConvs } =
    useConversations(modeFilter);
  const conversations = (rawConversations ?? []).filter((c) =>
    channelFilter === "ALL" ? true : c.channel === channelFilter
  );
  const { data: leads } = useLeads({ limit: 100 });
  const { data: messages, isLoading: loadingMsgs } =
    useConversationMessages(selectedConvId);

  const sendMessage = useSendManualMessage();
  const pauseAI = usePauseAI();
  const resumeAI = useResumeAI();
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [selectedConvId, messages?.length]);

  useEffect(() => {
    if (!selectedConvId && conversations && conversations.length > 0) {
      setSelectedConvId(conversations[0].id);
    }
  }, [conversations, selectedConvId]);

  const selectedConv =
    conversations?.find((c) => c.id === selectedConvId) ?? null;

  const getLeadLabel = (leadId: string) => {
    const match = leads?.find((l) => l.id === leadId);
    if (!match) return `Lead ${leadId.slice(0, 6)}`;
    const contact = match.whatsapp_phone
      ? `+${match.whatsapp_phone}`
      : match.instagram_username
        ? `@${match.instagram_username}`
        : match.instagram_user_id
          ? `IG ${match.instagram_user_id.slice(-6)}`
          : "Contact";
    return match.name ? `${match.name} (${contact})` : contact;
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedConvId || !replyText.trim() || sendMessage.isPending) return;
    await sendMessage.mutateAsync({
      conversationId: selectedConvId,
      content: replyText.trim(),
    });
    setReplyText("");
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Live Inbox
          </h1>
          <p className="text-sm text-muted-foreground">
            Monitor WhatsApp &amp; Instagram AI conversations in real time or pause AI to take over manually.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex h-9 items-center rounded-lg border bg-muted/40 p-1 text-xs">
            {[
              { value: "ALL", label: "All" },
              { value: "WHATSAPP", label: "WhatsApp" },
              { value: "INSTAGRAM", label: "Instagram" },
            ].map((tab) => (
              <button
                key={tab.value}
                type="button"
                onClick={() => setChannelFilter(tab.value)}
                className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                  channelFilter === tab.value
                    ? "bg-background text-foreground shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <div className="w-40">
            <Select
              value={modeFilter}
              onValueChange={(val) => val && setModeFilter(val)}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Filter by mode" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Modes</SelectItem>
                {CONVERSATION_MODE_OPTIONS.map((m) => (
                  <SelectItem key={m} value={m}>
                    {m}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        {/* Conversation List */}
        <Card className="lg:col-span-4 flex flex-col h-[calc(100vh-11.5rem)] min-h-[440px] max-h-[680px] overflow-hidden">
          <CardHeader className="pb-3 border-b shrink-0">
            <CardTitle className="text-sm font-semibold">
              Conversations ({conversations?.length ?? 0})
            </CardTitle>
          </CardHeader>
          <div className="flex-1 min-h-0 overflow-y-auto">
            <CardContent className="p-2 space-y-1">
              {loadingConvs ? (
                <div className="space-y-2 p-2">
                  <Skeleton className="h-14 w-full" />
                  <Skeleton className="h-14 w-full" />
                </div>
              ) : (conversations ?? []).length === 0 ? (
                <p className="text-xs text-muted-foreground text-center py-10">
                  No conversations found.
                </p>
              ) : (
                (conversations ?? []).map((conv) => (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => setSelectedConvId(conv.id)}
                    className={`w-full min-w-0 overflow-hidden rounded-md p-3 text-left transition-colors border ${
                      selectedConvId === conv.id
                        ? "bg-primary/5 border-primary/40"
                        : "border-transparent hover:bg-muted/50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 min-w-0">
                      <span className="font-medium text-xs truncate min-w-0">
                        {getLeadLabel(conv.lead_id)}
                      </span>
                      <div className="flex items-center gap-1 shrink-0">
                        <Badge
                          variant="outline"
                          className={
                            conv.channel === "INSTAGRAM"
                              ? "text-[10px] border-pink-500/40 text-pink-500"
                              : "text-[10px] border-emerald-500/40 text-emerald-500"
                          }
                        >
                          {conv.channel === "INSTAGRAM" ? "IG" : "WA"}
                        </Badge>
                        <Badge
                          variant="outline"
                          className={`text-[10px] ${getStatusColorClass(
                            conv.mode
                          )}`}
                        >
                          {conv.mode}
                        </Badge>
                      </div>
                    </div>
                    <p className="text-[11px] text-muted-foreground mt-1">
                      Last message {formatRelativeTime(conv.last_message_at)}
                    </p>
                  </button>
                ))
              )}
            </CardContent>
          </div>
        </Card>

        {/* Active Message Thread */}
        <Card className="lg:col-span-8 flex flex-col h-[calc(100vh-11.5rem)] min-h-[440px] max-h-[680px] overflow-hidden">
          {selectedConv ? (
            <>
              <CardHeader className="pb-3 border-b flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between sm:gap-3 shrink-0">
                <div className="min-w-0">
                  <CardTitle className="text-base truncate">
                    {getLeadLabel(selectedConv.lead_id)}
                  </CardTitle>
                  <p className="text-xs text-muted-foreground">
                    Mode: {selectedConv.mode}
                  </p>
                </div>
                <div className="flex items-center gap-2 w-full sm:w-auto shrink-0">
                  <Button
                    size="sm"
                    variant="outline"
                    className="flex-1 sm:flex-initial"
                    onClick={() => setOpenMeetDialog(true)}
                  >
                    <Video className="mr-1.5 h-4 w-4 shrink-0" />
                    Schedule Meet
                  </Button>
                  {selectedConv.mode === "AI_ACTIVE" ? (
                    <Button
                      size="sm"
                      variant="outline"
                      className="flex-1 sm:flex-initial"
                      disabled={pauseAI.isPending}
                      onClick={() => void pauseAI.mutateAsync(selectedConv.id)}
                    >
                      <PauseCircle className="mr-1.5 h-4 w-4 shrink-0" />
                      <span className="sm:hidden">Pause AI</span>
                      <span className="hidden sm:inline">Pause AI (Take Over)</span>
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      className="flex-1 sm:flex-initial"
                      disabled={resumeAI.isPending}
                      onClick={() => void resumeAI.mutateAsync(selectedConv.id)}
                    >
                      <PlayCircle className="mr-1.5 h-4 w-4 shrink-0" />
                      Resume AI
                    </Button>
                  )}
                </div>
              </CardHeader>

              <div className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden p-4">
                {loadingMsgs ? (
                  <div className="space-y-3">
                    <Skeleton className="h-12 w-2/3" />
                    <Skeleton className="h-12 w-2/3 ml-auto" />
                  </div>
                ) : (messages ?? []).length === 0 ? (
                  <div className="text-center text-sm text-muted-foreground py-16">
                    No messages in this conversation yet.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {(messages ?? []).map((msg) => {
                      const isInbound = msg.direction === "INBOUND";
                      return (
                        <div
                          key={msg.id}
                          className={`flex flex-col gap-1 ${
                            isInbound ? "items-start" : "items-end"
                          }`}
                        >
                          <div
                            className={`max-w-[80%] min-w-0 rounded-lg px-3.5 py-2 text-sm ${
                              isInbound
                                ? "bg-muted text-foreground"
                                : "bg-primary text-primary-foreground"
                            }`}
                          >
                            <div className="flex items-center gap-1.5 text-[10px] opacity-75 mb-0.5">
                              {msg.sender_type === "AI" ? (
                                <Bot className="h-3 w-3" />
                              ) : (
                                <UserIcon className="h-3 w-3" />
                              )}
                              <span>{msg.sender_type}</span>
                            </div>
                            <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere]">
                              {msg.content || `[${msg.message_type}]`}
                            </p>
                          </div>
                          <span className="text-[10px] text-muted-foreground px-1">
                            {formatDateTime(msg.created_at)} •{" "}
                            {msg.delivery_status}
                          </span>
                        </div>
                      );
                    })}
                    <div ref={bottomRef} />
                  </div>
                )}
              </div>

              <form onSubmit={handleSend} className="p-3 border-t flex gap-2 shrink-0">
                {selectedConv.channel !== "INSTAGRAM" && (
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    title="Send approved WhatsApp template"
                    onClick={() => {
                      const first = approvedTemplates[0] ?? null;
                      setSelectedTpl(first);
                      setTplVars(
                        first ? Array(first.variable_count).fill("") : []
                      );
                      setOpenTemplateDialog(true);
                    }}
                  >
                    <FileText className="h-4 w-4" />
                  </Button>
                )}
                <Input
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder={
                    selectedConv.channel === "INSTAGRAM"
                      ? "Send manual Instagram DM reply (switches mode to HUMAN_ACTIVE)..."
                      : "Send manual WhatsApp reply (switches mode to HUMAN_ACTIVE)..."
                  }
                  disabled={sendMessage.isPending}
                />
                <Button
                  type="submit"
                  size="icon"
                  disabled={sendMessage.isPending}
                >
                  {sendMessage.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="h-4 w-4" />
                  )}
                </Button>
              </form>
            </>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-muted-foreground space-y-2">
              <MessageSquare className="h-8 w-8 opacity-40" />
              <p className="text-sm">Select a conversation to view messages</p>
            </div>
          )}
        </Card>
      </div>

      {selectedConv && (
        <ScheduleMeetDialog
          open={openMeetDialog}
          onOpenChange={setOpenMeetDialog}
          leadId={selectedConv.lead_id}
          leadName={getLeadLabel(selectedConv.lead_id)}
        />
      )}

      {selectedConv && (
        <Dialog open={openTemplateDialog} onOpenChange={setOpenTemplateDialog}>
          <DialogContent className="max-w-md">
            <DialogHeader>
              <DialogTitle>Send Approved Template</DialogTitle>
              <DialogDescription>
                Use an approved Meta template to message{" "}
                {getLeadLabel(selectedConv.lead_id)} (works even outside the
                24h window).
              </DialogDescription>
            </DialogHeader>
            {approvedTemplates.length === 0 ? (
              <p className="text-sm text-muted-foreground py-4 text-center">
                No approved Meta templates found yet. Create &amp; submit one in
                the Templates page.
              </p>
            ) : (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label className="text-xs">Template</Label>
                  <select
                    value={selectedTpl?.name ?? ""}
                    onChange={(e) => {
                      const found =
                        approvedTemplates.find(
                          (t) => t.name === e.target.value
                        ) ?? null;
                      setSelectedTpl(found);
                      setTplVars(
                        found ? Array(found.variable_count).fill("") : []
                      );
                    }}
                    className="h-9 w-full rounded-md border bg-background px-3 text-sm"
                  >
                    {approvedTemplates.map((t) => (
                      <option key={`${t.id}-${t.name}`} value={t.name}>
                        {t.name} ({t.language})
                      </option>
                    ))}
                  </select>
                </div>

                {selectedTpl && (
                  <>
                    <div className="rounded-md border bg-muted/30 p-3 text-xs whitespace-pre-wrap">
                      {selectedTpl.body_text}
                    </div>
                    {selectedTpl.variable_count > 0 && (
                      <div className="space-y-2">
                        <Label className="text-xs">Variables</Label>
                        {Array.from({ length: selectedTpl.variable_count }).map(
                          (_, idx) => (
                            <Input
                              key={idx}
                              value={tplVars[idx] ?? ""}
                              onChange={(e) => {
                                const next = [...tplVars];
                                next[idx] = e.target.value;
                                setTplVars(next);
                              }}
                              placeholder={`Value for {{${idx + 1}}}`}
                              className="h-8 text-xs"
                            />
                          )
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setOpenTemplateDialog(false)}
              >
                Cancel
              </Button>
              {approvedTemplates.length > 0 && selectedTpl && (
                <Button
                  type="button"
                  disabled={sendMessage.isPending}
                  onClick={async () => {
                    let rendered = selectedTpl.body_text;
                    tplVars.forEach((v, idx) => {
                      rendered = rendered.replaceAll(
                        `{{${idx + 1}}}`,
                        v || `{{${idx + 1}}}`
                      );
                    });
                    await sendMessage.mutateAsync({
                      conversationId: selectedConv.id,
                      content: rendered,
                      templateName: selectedTpl.name,
                      templateLanguage: selectedTpl.language,
                      templateVariables: tplVars,
                    });
                    setOpenTemplateDialog(false);
                  }}
                >
                  {sendMessage.isPending && (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  )}
                  Send Template
                </Button>
              )}
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
