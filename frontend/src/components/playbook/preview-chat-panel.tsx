"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2, RotateCcw, Send, User as UserIcon } from "lucide-react";
import { LeadFlowLogo } from "@/components/brand/leadflow-logo";
import { useTestChat } from "@/hooks/use-onboarding";
import type { TestChatResponse, TestChatTurn } from "@/types/api";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";

interface ChatEntry extends TestChatTurn {
  meta?: Omit<TestChatResponse, "reply" | "system_instruction_preview">;
}

export function PreviewChatPanel() {
  const [useDraft, setUseDraft] = useState(true);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const testChat = useTestChat();
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, testChat.isPending]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || testChat.isPending) return;

    const history: TestChatTurn[] = messages.map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, { role: "user", content: trimmed }]);
    setInput("");

    try {
      const res = await testChat.mutateAsync({
        message: trimmed,
        use_draft: useDraft,
        history,
      });

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply,
          meta: {
            detected_language: res.detected_language,
            intent: res.intent,
            interested_service: res.interested_service,
            budget_min: res.budget_min,
            budget_max: res.budget_max,
            timeline: res.timeline,
            suggested_tags: res.suggested_tags,
            human_handoff_requested: res.human_handoff_requested,
            confidence: res.confidence,
            playbook_version_used: res.playbook_version_used,
          },
        },
      ]);
    } catch {
      // Error toast handled by hook
    }
  };

  return (
    <Card className="flex flex-col h-[calc(100vh-15rem)] min-h-[420px] max-h-[620px] overflow-hidden">
      <CardHeader className="pb-3 border-b shrink-0">
        <div className="flex items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base flex items-center gap-2">
              <LeadFlowLogo size={18} />
              AI Agent Sandbox
            </CardTitle>
            <CardDescription className="text-xs">
              Isolated test chat — no WhatsApp messages sent
            </CardDescription>
          </div>
          <Button
            variant="ghost"
            size="icon"
            title="Reset conversation"
            onClick={() => setMessages([])}
          >
            <RotateCcw className="h-4 w-4" />
          </Button>
        </div>
        <div className="flex items-center gap-2 pt-2">
          <Switch
            id="use-draft"
            checked={useDraft}
            onCheckedChange={setUseDraft}
          />
          <Label htmlFor="use-draft" className="text-xs cursor-pointer">
            Test against {useDraft ? "Draft Playbook" : "Published Playbook"}
          </Label>
        </div>
      </CardHeader>

      <div className="flex-1 min-h-0 overflow-y-auto p-4">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center py-16 text-muted-foreground space-y-2">
            <LeadFlowLogo size={36} className="opacity-80" />
            <p className="text-sm font-medium">Test your AI assistant</p>
            <p className="text-xs max-w-xs">
              Try asking about pricing, services, or say something in Hindi or
              Hinglish to verify your playbook before publishing.
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={`flex flex-col gap-1.5 ${
                  msg.role === "user" ? "items-end" : "items-start"
                }`}
              >
                <div
                  className={`flex items-start gap-2 max-w-[88%] rounded-lg px-3 py-2 text-sm ${
                    msg.role === "user"
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted text-foreground"
                  }`}
                >
                  {msg.role === "assistant" && (
                    <LeadFlowLogo size={18} className="mt-0.5" />
                  )}
                  <span className="whitespace-pre-wrap">{msg.content}</span>
                  {msg.role === "user" && (
                    <UserIcon className="h-4 w-4 mt-0.5 shrink-0 opacity-70" />
                  )}
                </div>

                {msg.meta && (
                  <div className="flex flex-wrap gap-1 px-1">
                    <Badge variant="outline" className="text-[10px]">
                      v{msg.meta.playbook_version_used}
                    </Badge>
                    <Badge variant="outline" className="text-[10px]">
                      {msg.meta.detected_language}
                    </Badge>
                    {msg.meta.interested_service && (
                      <Badge variant="secondary" className="text-[10px]">
                        {msg.meta.interested_service}
                      </Badge>
                    )}
                    {msg.meta.human_handoff_requested && (
                      <Badge variant="destructive" className="text-[10px]">
                        Handoff Triggered
                      </Badge>
                    )}
                  </div>
                )}
              </div>
            ))}
            {testChat.isPending && (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Gemini is thinking...</span>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      <form onSubmit={handleSend} className="p-3 border-t flex gap-2 shrink-0">
        <Input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a simulated customer message..."
          disabled={testChat.isPending}
        />
        <Button type="submit" size="icon" disabled={testChat.isPending}>
          <Send className="h-4 w-4" />
        </Button>
      </form>
    </Card>
  );
}
