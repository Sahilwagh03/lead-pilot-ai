"use client";

import { useMemo, useState } from "react";
import {
  Calendar,
  ExternalLink,
  Plus,
  XCircle,
} from "lucide-react";
import { useLeads } from "@/hooks/use-leads";
import {
  useAllMeetings,
  useCancelMeeting,
} from "@/hooks/use-meetings";
import { ScheduleMeetDialog } from "@/components/meetings/schedule-meet-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

const STATUS_STYLE: Record<string, string> = {
  SCHEDULED:
    "bg-emerald-500/15 text-emerald-600 border-emerald-500/30 dark:text-emerald-300",
  COMPLETED:
    "bg-blue-500/15 text-blue-600 border-blue-500/30 dark:text-blue-300",
  CANCELLED:
    "bg-rose-500/15 text-rose-600 border-rose-500/30 dark:text-rose-300",
};

export default function MeetingsPage() {
  const { data: meetings, isLoading: loadingMeetings } = useAllMeetings();
  const { data: leads } = useLeads({ limit: 100 });
  const cancelMeeting = useCancelMeeting();

  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [pickLeadOpen, setPickLeadOpen] = useState(false);
  const [selectedLeadId, setSelectedLeadId] = useState<string>("");
  const [scheduleOpen, setScheduleOpen] = useState(false);

  const leadMap = useMemo(() => {
    const map = new Map<string, { name: string; phone: string }>();
    for (const l of leads ?? []) {
      const contact =
        l.whatsapp_phone ||
        (l.instagram_username ? `@${l.instagram_username}` : "Lead");
      map.set(l.id, {
        name: l.name || contact,
        phone: contact,
      });
    }
    return map;
  }, [leads]);

  const filteredMeetings = useMemo(() => {
    const list = meetings ?? [];
    if (statusFilter === "ALL") return list;
    return list.filter((m) => m.status === statusFilter);
  }, [meetings, statusFilter]);

  const stats = useMemo(() => {
    const list = meetings ?? [];
    return {
      total: list.length,
      scheduled: list.filter((m) => m.status === "SCHEDULED").length,
      completed: list.filter((m) => m.status === "COMPLETED").length,
      cancelled: list.filter((m) => m.status === "CANCELLED").length,
    };
  }, [meetings]);

  const selectedLead = selectedLeadId ? leadMap.get(selectedLeadId) : undefined;

  const handleOpenSchedule = () => {
    if (!selectedLeadId && leads && leads.length > 0) {
      setSelectedLeadId(leads[0].id);
    }
    setPickLeadOpen(true);
  };

  const handleConfirmLead = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedLeadId) return;
    setPickLeadOpen(false);
    setScheduleOpen(true);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Meetings</h1>
          <p className="text-sm text-muted-foreground">
            Upcoming and past Google Meet sessions.
          </p>
        </div>
        <Button
          onClick={handleOpenSchedule}
          disabled={!leads || leads.length === 0}
        >
          <Plus className="mr-2 h-4 w-4" />
          Schedule Meeting
        </Button>
      </div>

      {/* Summary KPIs */}
      <div className="grid gap-4 sm:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Meetings</CardDescription>
            <CardTitle className="text-2xl">{stats.total}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Scheduled</CardDescription>
            <CardTitle className="text-2xl text-emerald-500">
              {stats.scheduled}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Completed</CardDescription>
            <CardTitle className="text-2xl text-blue-500">
              {stats.completed}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Cancelled</CardDescription>
            <CardTitle className="text-2xl text-muted-foreground">
              {stats.cancelled}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Meetings Table */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle>Scheduled Sessions</CardTitle>
            <Select
              value={statusFilter}
              onValueChange={(v) => setStatusFilter(v ?? "ALL")}
            >
              <SelectTrigger className="w-[170px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Statuses</SelectItem>
                <SelectItem value="SCHEDULED">Scheduled</SelectItem>
                <SelectItem value="COMPLETED">Completed</SelectItem>
                <SelectItem value="CANCELLED">Cancelled</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <CardContent>
          {loadingMeetings ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : filteredMeetings.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 text-center">
              <Calendar className="mb-3 h-10 w-10 text-muted-foreground/60" />
              <p className="text-sm font-medium">No meetings found</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Schedule a discovery call with a lead or let your AI agent book
                meetings automatically.
              </p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Meeting</TableHead>
                  <TableHead>Lead</TableHead>
                  <TableHead>Date & Time</TableHead>
                  <TableHead>Booked By</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredMeetings.map((m) => {
                  const lead = leadMap.get(m.lead_id);
                  const startDate = new Date(m.start_time);
                  return (
                    <TableRow key={m.id}>
                      <TableCell className="max-w-[260px] whitespace-normal">
                        <div className="line-clamp-2 font-medium leading-snug">
                          {m.title}
                        </div>
                        {m.attendee_email && (
                          <div className="truncate text-xs text-muted-foreground">
                            {m.attendee_email}
                          </div>
                        )}
                      </TableCell>
                      <TableCell className="whitespace-normal">
                        <div className="text-sm font-medium">
                          {lead?.name ?? "Lead"}
                        </div>
                        {lead?.phone && (
                          <div className="text-xs text-muted-foreground">
                            {lead.phone}
                          </div>
                        )}
                      </TableCell>
                      <TableCell className="whitespace-normal text-xs">
                        <div>{startDate.toLocaleString()}</div>
                        <div className="text-muted-foreground">
                          {m.timezone}
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline">{m.booked_by}</Badge>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant="outline"
                          className={STATUS_STYLE[m.status] ?? ""}
                        >
                          {m.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="inline-flex items-center gap-2">
                          {m.meet_link && m.status !== "CANCELLED" && (
                            <a
                              href={m.meet_link}
                              target="_blank"
                              rel="noreferrer"
                            >
                              <Button size="sm" variant="outline">
                                Join Meet
                                <ExternalLink className="ml-1.5 h-3.5 w-3.5" />
                              </Button>
                            </a>
                          )}
                          {m.status === "SCHEDULED" && (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="text-destructive hover:text-destructive"
                              disabled={cancelMeeting.isPending}
                              onClick={() => cancelMeeting.mutate(m.id)}
                            >
                              <XCircle className="mr-1 h-3.5 w-3.5" />
                              Cancel
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Pick Lead Dialog */}
      <Dialog open={pickLeadOpen} onOpenChange={setPickLeadOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Select Lead for Meeting</DialogTitle>
            <DialogDescription>
              Choose which lead you want to schedule a Google Meet with.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleConfirmLead} className="space-y-4">
            <div className="space-y-1.5">
              <Label>Lead</Label>
              <Select
                value={selectedLeadId}
                onValueChange={(v) => setSelectedLeadId(v ?? "")}
              >
                <SelectTrigger>
                  <SelectValue placeholder="Choose a lead" />
                </SelectTrigger>
                <SelectContent>
                  {(leads ?? []).map((lead) => (
                    <SelectItem key={lead.id} value={lead.id}>
                      {lead.name || lead.whatsapp_phone} ({lead.whatsapp_phone})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setPickLeadOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={!selectedLeadId}>
                Continue
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {selectedLeadId && (
        <ScheduleMeetDialog
          open={scheduleOpen}
          onOpenChange={setScheduleOpen}
          leadId={selectedLeadId}
          leadName={selectedLead?.name}
        />
      )}
    </div>
  );
}
