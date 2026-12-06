"use client";

import { useState } from "react";
import Link from "next/link";
import { Calendar, ExternalLink, Loader2, Video } from "lucide-react";
import {
  useGoogleMeetStatus,
  useScheduleMeeting,
} from "@/hooks/use-meetings";
import { Button } from "@/components/ui/button";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";

interface ScheduleMeetDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  leadId: string;
  leadName?: string | null;
  defaultTitle?: string;
}

function getDefaultLocalDateTime(): string {
  const d = new Date(Date.now() + 24 * 60 * 60 * 1000);
  d.setHours(11, 0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

export function ScheduleMeetDialog({
  open,
  onOpenChange,
  leadId,
  leadName,
  defaultTitle,
}: ScheduleMeetDialogProps) {
  const { data: googleStatus, isLoading: loadingStatus } = useGoogleMeetStatus();
  const scheduleMutation = useScheduleMeeting();

  const [title, setTitle] = useState(
    defaultTitle || `Discovery Call${leadName ? ` — ${leadName}` : ""}`
  );
  const [dateTime, setDateTime] = useState(getDefaultLocalDateTime);
  const [duration, setDuration] = useState("30");
  const [attendeeEmail, setAttendeeEmail] = useState("");
  const [description, setDescription] = useState("");
  const [sendWhatsApp, setSendWhatsApp] = useState(true);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const isoStart = new Date(dateTime).toISOString();
    await scheduleMutation.mutateAsync({
      lead_id: leadId,
      title: title.trim(),
      description: description.trim() || undefined,
      start_time: isoStart,
      duration_minutes: Number(duration) || 30,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata",
      attendee_email: attendeeEmail.trim() || undefined,
      send_whatsapp_notification: sendWhatsApp,
    });
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Video className="h-4 w-4 text-primary" />
            Schedule Google Meet
          </DialogTitle>
          <DialogDescription>
            Creates a Google Calendar event with an instant Google Meet link for{" "}
            <span className="font-medium text-foreground">
              {leadName || "this lead"}
            </span>
            .
          </DialogDescription>
        </DialogHeader>

        {!loadingStatus && !googleStatus?.connected ? (
          <div className="rounded-lg border bg-muted/40 p-4 space-y-3 text-sm">
            <p className="font-medium">Google Meet is not connected yet</p>
            <p className="text-xs text-muted-foreground">
              Connect your Google Calendar account in Settings to automatically
              generate Google Meet links and send calendar invites.
            </p>
            <Button asChild size="sm" className="w-full">
              <Link href="/dashboard/settings?tab=integrations">
                <ExternalLink className="mr-1.5 h-3.5 w-3.5" />
                Connect Google Meet in Settings
              </Link>
            </Button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <Label>Meeting Title *</Label>
              <Input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label>Date &amp; Time *</Label>
                <Input
                  type="datetime-local"
                  value={dateTime}
                  onChange={(e) => setDateTime(e.target.value)}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label>Duration</Label>
                <Select value={duration} onValueChange={(v) => v && setDuration(v)}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="15">15 minutes</SelectItem>
                    <SelectItem value="30">30 minutes</SelectItem>
                    <SelectItem value="45">45 minutes</SelectItem>
                    <SelectItem value="60">60 minutes</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label>Lead Email (optional, sends Calendar invite)</Label>
              <Input
                type="email"
                placeholder="lead@company.com"
                value={attendeeEmail}
                onChange={(e) => setAttendeeEmail(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>Agenda / Notes (optional)</Label>
              <Textarea
                rows={2}
                placeholder="Discuss campaign scope, deliverables & pricing..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>

            <div className="flex items-center justify-between rounded-md border px-3 py-2">
              <Label htmlFor="send-wa-meet" className="text-xs cursor-pointer">
                Send Google Meet link to lead on WhatsApp
              </Label>
              <Switch
                id="send-wa-meet"
                checked={sendWhatsApp}
                onCheckedChange={setSendWhatsApp}
              />
            </div>

            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => onOpenChange(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={scheduleMutation.isPending}>
                {scheduleMutation.isPending ? (
                  <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                ) : (
                  <Calendar className="mr-1.5 h-4 w-4" />
                )}
                Create Google Meet
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
