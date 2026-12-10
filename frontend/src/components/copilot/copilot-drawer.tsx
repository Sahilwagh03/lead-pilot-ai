"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronRight,
  Eye,
  Loader2,
  RefreshCw,
  Send,
  Undo2,
  X,
} from "lucide-react";
import { toast } from "sonner";
import {
  useApplyProposal,
  useCreateCopilotSession,
  useDiscardProposal,
  usePreviewProposal,
  useSendCopilotMessage,
  useUndoCopilotChange,
} from "@/hooks/use-copilot";
import type { CopilotMessageResponse, CopilotTurn } from "@/types/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { LeadFlowLogo } from "@/components/brand/leadflow-logo";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  turn?: CopilotTurn;
  proposalId?: string | null;
}

interface CopilotDrawerProps {
  open: boolean;
  onClose: () => void;
  onApplied?: () => void;
}

export function CopilotDrawer({
  open,
  onClose,
  onApplied,
}: CopilotDrawerProps) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [previewState, setPreviewState] = useState<{
    proposalId: string;
    beforeReply: string;
    afterReply: string;
    suggestedMessages: string[];
  } | null>(null);
  const [previewMessage, setPreviewMessage] = useState("");

  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const createSession = useCreateCopilotSession();
  const sendMessage = useSendCopilotMessage();
  const previewProposal = usePreviewProposal();
  const applyProposal = useApplyProposal();
  const discardProposal = useDiscardProposal();
  const undoChange = useUndoCopilotChange();

  // Start a session when the drawer opens
  useEffect(() => {
    if (open && !sessionId) {
      createSession.mutateAsync().then((sess) => {
        setSessionId(sess.id);
        setMessages([
          {
            role: "assistant",
            content:
              "Hi! I'm your AI Playbook Copilot. Tell me what you'd like to change — pricing, tone, services, policies, qualification questions — and I'll propose the exact change for you to review before it goes live.",
          },
        ]);
      });
    }
    // Reset on close
    if (!open) {
      setPreviewState(null);
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  // Scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, previewState]);

  const handleSend = async () => {
    const content = input.trim();
    if (!content || !sessionId || sendMessage.isPending) return;

    setInput("");
    setPreviewState(null);

    setMessages((prev) => [...prev, { role: "user", content }]);

    let response: CopilotMessageResponse;
    try {
      response = await sendMessage.mutateAsync({ sessionId, content });
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "Something went wrong. Please try again.",
        },
      ]);
      return;
    }

    const { turn, proposal_id } = response;

    setMessages((prev) => [
      ...prev,
      {
        role: "assistant",
        content: turn.message,
        turn,
        proposalId: proposal_id,
      },
    ]);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const handlePreview = async (proposalId: string, msg?: string) => {
    const testMsg =
      msg || previewMessage || "What are your services and pricing?";
    const result = await previewProposal.mutateAsync({
      proposalId,
      message: testMsg,
    });
    setPreviewState({
      proposalId,
      beforeReply: result.before_reply,
      afterReply: result.after_reply,
      suggestedMessages: result.suggested_messages,
    });
    setPreviewMessage(testMsg);
  };

  const handleApply = async (proposalId: string) => {
    await applyProposal.mutateAsync(proposalId);
    setPreviewState(null);
    setMessages((prev) =>
      prev.map((m) =>
        m.proposalId === proposalId
          ? { ...m, proposalId: null } // hide the action buttons
          : m,
      ),
    );
    onApplied?.();
  };

  const handleDiscard = async (proposalId: string) => {
    await discardProposal.mutateAsync(proposalId);
    setPreviewState(null);
    setMessages((prev) =>
      prev.map((m) =>
        m.proposalId === proposalId ? { ...m, proposalId: null } : m,
      ),
    );
  };

  const handleUndo = async () => {
    await undoChange.mutateAsync();
    onApplied?.();
  };

  const handleNewSession = () => {
    setSessionId(null);
    setMessages([]);
    setPreviewState(null);
    setInput("");
    // Will re-trigger session creation on next render
    createSession.mutateAsync().then((sess) => {
      setSessionId(sess.id);
      setMessages([
        {
          role: "assistant",
          content:
            "New session started. What would you like to change about your AI assistant?",
        },
      ]);
    });
  };

  return (
    <Sheet open={open} onOpenChange={(next) => !next && onClose()}>
      <SheetContent
        side="right"
        showCloseButton={false}
        className="w-full gap-0 bg-background p-0 sm:max-w-lg lg:max-w-xl"
        onOpenAutoFocus={(e) => {
          e.preventDefault();
          textareaRef.current?.focus();
        }}
      >
        {/* Header */}
        <SheetHeader className="flex-row items-center justify-between gap-3 border-b px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="bg-brand-gradient flex size-8 shrink-0 items-center justify-center rounded-lg text-white shadow-sm">
              <LeadFlowLogo variant="white" size={18} />
            </div>
            <div>
              <SheetTitle className="text-sm font-semibold">
                AI Copilot
              </SheetTitle>
              <SheetDescription className="text-xs">
                Playbook editor
              </SheetDescription>
            </div>
          </div>
          <div className="flex items-center gap-1">
            <Button
              size="icon"
              variant="ghost"
              title="New session"
              onClick={handleNewSession}
              disabled={createSession.isPending}
            >
              <RefreshCw className="h-4 w-4" />
            </Button>
            <SheetClose asChild>
              <Button size="icon" variant="ghost" title="Close">
                <X className="h-4 w-4" />
                <span className="sr-only">Close</span>
              </Button>
            </SheetClose>
          </div>
        </SheetHeader>

        {/* Messages */}
        <ScrollArea className="min-h-0 flex-1 px-4 py-3">
          <div className="space-y-4">
            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={`flex gap-2.5 ${msg.role === "user" ? "flex-row-reverse" : ""}`}
              >
                {msg.role === "assistant" && (
                  <div className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10">
                    <Bot className="h-3.5 w-3.5 text-primary" />
                  </div>
                )}
                <div
                  className={`max-w-[85%] space-y-2 ${
                    msg.role === "user" ? "items-end" : "items-start"
                  }`}
                >
                  <div
                    className={`rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                      msg.role === "user"
                        ? "bg-primary text-primary-foreground"
                        : "bg-muted"
                    }`}
                  >
                    {msg.content}
                  </div>

                  {/* Proposal actions */}
                  {msg.turn?.kind === "proposal" && msg.proposalId && (
                    <div className="space-y-2">
                      {/* Ops summary */}
                      {msg.turn.ops.length > 0 && (
                        <div className="rounded-lg border bg-muted/50 px-3 py-2 text-xs space-y-1">
                          <p className="font-medium text-foreground">
                            Proposed changes:
                          </p>
                          {msg.turn.ops.map((op, oi) => (
                            <div
                              key={oi}
                              className="flex items-start gap-1.5 text-muted-foreground"
                            >
                              <ChevronRight className="mt-0.5 h-3 w-3 shrink-0" />
                              <span>
                                <span className="font-mono text-primary">
                                  {op.op}
                                </span>{" "}
                                on <span className="font-mono">{op.path}</span>
                                {op.reason && ` — ${op.reason}`}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}

                      {/* Warnings */}
                      {msg.turn.warnings?.map((w, wi) => (
                        <div
                          key={wi}
                          className="flex items-start gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
                        >
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          {w}
                        </div>
                      ))}

                      {/* Action buttons */}
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 text-xs"
                          disabled={previewProposal.isPending}
                          onClick={() => void handlePreview(msg.proposalId!)}
                        >
                          {previewProposal.isPending ? (
                            <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                          ) : (
                            <Eye className="mr-1 h-3 w-3" />
                          )}
                          Preview
                        </Button>
                        <Button
                          size="sm"
                          className="h-7 text-xs"
                          disabled={applyProposal.isPending}
                          onClick={() => void handleApply(msg.proposalId!)}
                        >
                          {applyProposal.isPending ? (
                            <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                          ) : (
                            <CheckCircle2 className="mr-1 h-3 w-3" />
                          )}
                          Apply
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          className="h-7 text-xs text-muted-foreground"
                          disabled={discardProposal.isPending}
                          onClick={() => void handleDiscard(msg.proposalId!)}
                        >
                          Discard
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Clarify indicator */}
                  {msg.turn?.kind === "clarify" && (
                    <Badge variant="secondary" className="text-xs">
                      Needs more info
                    </Badge>
                  )}
                </div>
              </div>
            ))}

            {/* Loading indicator */}
            {sendMessage.isPending && (
              <div className="flex gap-2.5">
                <div className="mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10">
                  <Bot className="h-3.5 w-3.5 text-primary" />
                </div>
                <div className="rounded-2xl bg-muted px-4 py-3">
                  <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                </div>
              </div>
            )}
          </div>
          <div ref={bottomRef} />
        </ScrollArea>

        {/* Preview panel */}
        {previewState && (
          <div className="border-t bg-muted/40 px-4 py-3 space-y-3">
            <div className="flex items-center justify-between">
              <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                Preview: before vs after
              </p>
              <Button
                size="sm"
                variant="ghost"
                className="h-6 text-xs"
                onClick={() => setPreviewState(null)}
              >
                Close
              </Button>
            </div>

            {/* Quick sample buttons */}
            {previewState.suggestedMessages.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {previewState.suggestedMessages.map((msg, i) => (
                  <button
                    key={i}
                    onClick={() =>
                      void handlePreview(previewState.proposalId, msg)
                    }
                    className="rounded-full border bg-background px-2.5 py-1 text-xs hover:bg-muted transition-colors"
                  >
                    {msg}
                  </button>
                ))}
              </div>
            )}

            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="rounded-lg border bg-background p-2.5 space-y-1">
                <p className="font-medium text-muted-foreground">Before</p>
                <p className="text-foreground leading-relaxed">
                  {previewState.beforeReply}
                </p>
              </div>
              <div className="rounded-lg border border-primary/20 bg-primary/5 p-2.5 space-y-1">
                <p className="font-medium text-primary">After</p>
                <p className="text-foreground leading-relaxed">
                  {previewState.afterReply}
                </p>
              </div>
            </div>
          </div>
        )}

        <Separator />

        {/* Undo button (shown when last version was COPILOT) */}
        <div className="flex items-center gap-2 px-4 py-2">
          <Button
            size="sm"
            variant="ghost"
            className="h-7 text-xs text-muted-foreground"
            onClick={() => void handleUndo()}
            disabled={undoChange.isPending}
          >
            {undoChange.isPending ? (
              <Loader2 className="mr-1 h-3 w-3 animate-spin" />
            ) : (
              <Undo2 className="mr-1 h-3 w-3" />
            )}
            Undo last change
          </Button>
        </div>

        {/* Input */}
        <div className="border-t px-4 py-3">
          <div className="flex items-end gap-2">
            <Textarea
              ref={textareaRef}
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask me to change something… (Enter to send)"
              className="max-h-40 min-h-11 min-w-0 flex-1 resize-none overflow-y-auto text-sm [overflow-wrap:anywhere]"
              disabled={sendMessage.isPending || !sessionId}
            />
            <Button
              size="icon"
              onClick={() => void handleSend()}
              disabled={!input.trim() || sendMessage.isPending || !sessionId}
              className="shrink-0"
            >
              {sendMessage.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
            </Button>
          </div>
          <p className="mt-1.5 text-[11px] text-muted-foreground">
            Changes are proposed first — nothing goes live until you click
            Apply.
          </p>
        </div>
      </SheetContent>
    </Sheet>
  );
}
