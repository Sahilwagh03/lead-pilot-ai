"use client";

import { useState } from "react";
import Link from "next/link";
import { LeadMarketingPanel } from "@/components/messaging/lead-marketing-panel";
import { Calendar, ExternalLink, Loader2, Search, Sparkles, Trash2, Upload, Video, XCircle } from "lucide-react";
import {
  AwaitingReplyBadge,
  LeadChannelBadge,
  LeadContactHandle,
  getLeadContactLabel,
  isAwaitingReply,
} from "@/components/leads/lead-channel";
import {
  LEAD_STATUS_OPTIONS,
  LEAD_TEMPERATURE_OPTIONS,
} from "@/constants";
import { useDeleteLead, useLeadDetail, useLeads, useUpdateLead } from "@/hooks/use-leads";
import { useCancelMeeting, useLeadMeetings } from "@/hooks/use-meetings";
import { ScheduleMeetDialog } from "@/components/meetings/schedule-meet-dialog";
import type { LeadStatus, LeadTemperature } from "@/types/api";
import {
  formatCurrency,
  formatDateTime,
  formatRelativeTime,
  getStatusColorClass,
  getTemperatureColorClass,
} from "@/utils/formatters";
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
import { Input } from "@/components/ui/input";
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

export default function LeadsPipelinePage() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [tempFilter, setTempFilter] = useState("ALL");
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);

  const { data: leads, isLoading } = useLeads({
    search,
    status: statusFilter,
    temperature: tempFilter,
  });
  const { data: leadDetail, isLoading: loadingDetail } =
    useLeadDetail(selectedLeadId);
  const { data: leadMeetings } = useLeadMeetings(selectedLeadId);
  const cancelMeeting = useCancelMeeting();
  const updateLead = useUpdateLead();
  const deleteLead = useDeleteLead();
  const [openMeetDialog, setOpenMeetDialog] = useState(false);
  const [confirmDeleteLead, setConfirmDeleteLead] = useState<{
    id: string;
    label: string;
  } | null>(null);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Leads Pipeline</h1>
          <p className="text-sm text-muted-foreground">
            Track AI-qualified WhatsApp and Instagram leads, budgets, timelines,
            and scores.
          </p>
        </div>
        <Button asChild>
          <Link href="/dashboard/leads/import">
            <Upload className="h-4 w-4" /> Import leads
          </Link>
        </Button>
      </div>

      {/* Vercel-style Filter Toolbar */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-2.5 top-2 h-4 w-4 text-muted-foreground" />
          <Input
            className="pl-8"
            placeholder="Search name, phone or @username..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <Select
          value={statusFilter}
          onValueChange={(val) => val && setStatusFilter(val)}
        >
          <SelectTrigger className="w-full sm:w-44">
            <SelectValue placeholder="Filter by status" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All Statuses</SelectItem>
            {LEAD_STATUS_OPTIONS.map((s) => (
              <SelectItem key={s} value={s}>
                {s}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          value={tempFilter}
          onValueChange={(val) => val && setTempFilter(val)}
        >
          <SelectTrigger className="w-full sm:w-44">
            <SelectValue placeholder="Filter by temperature" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All Temperatures</SelectItem>
            {LEAD_TEMPERATURE_OPTIONS.map((t) => (
              <SelectItem key={t} value={t}>
                {t}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* Leads Data Table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Leads ({leads?.length ?? 0})
          </CardTitle>
          <CardDescription>
            Click any row to inspect AI qualification details or update status.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : (leads ?? []).length === 0 ? (
            <p className="text-sm text-muted-foreground py-8 text-center">
              No leads match your current filters.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Contact</TableHead>
                  <TableHead>Channel</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Temperature</TableHead>
                  <TableHead className="text-right">Score</TableHead>
                  <TableHead className="text-right">Last Active</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(leads ?? []).map((lead) => (
                  <TableRow
                    key={lead.id}
                    className="cursor-pointer"
                    onClick={() => setSelectedLeadId(lead.id)}
                  >
                    <TableCell>
                      <div className="font-medium">
                        {lead.name || "Unknown Contact"}
                      </div>
                      <div className="text-xs text-muted-foreground">
                        <LeadContactHandle lead={lead} />
                      </div>
                    </TableCell>
                    <TableCell>
                      <LeadChannelBadge lead={lead} />
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={getStatusColorClass(lead.current_status)}
                      >
                        {lead.current_status}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <span
                        className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${getTemperatureColorClass(
                          lead.temperature
                        )}`}
                      >
                        {lead.temperature}
                      </span>
                    </TableCell>
                    <TableCell className="text-right font-mono">
                      {lead.lead_score}
                    </TableCell>
                    <TableCell className="text-right text-muted-foreground">
                      <div className="flex flex-col items-end gap-1">
                        <span>{formatRelativeTime(lead.last_contact_at)}</span>
                        {isAwaitingReply(lead) && <AwaitingReplyBadge />}
                      </div>
                    </TableCell>
                    <TableCell
                      className="text-right"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <Button
                        size="icon"
                        variant="ghost"
                        className="h-7 w-7 text-destructive hover:text-destructive"
                        title="Delete lead"
                        onClick={() =>
                          setConfirmDeleteLead({
                            id: lead.id,
                            label: lead.name || getLeadContactLabel(lead),
                          })
                        }
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Lead Detail Modal */}
      <Dialog
        open={Boolean(selectedLeadId)}
        onOpenChange={(open) => !open && setSelectedLeadId(null)}
      >
        <DialogContent className="sm:max-w-xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{leadDetail?.name || "Lead Details"}</DialogTitle>
            <DialogDescription asChild>
              <div className="flex flex-wrap items-center gap-2">
                {leadDetail && <LeadChannelBadge lead={leadDetail} />}
                {leadDetail && <LeadContactHandle lead={leadDetail} />}
                <span>• Score {leadDetail?.lead_score ?? 0}</span>
              </div>
            </DialogDescription>
          </DialogHeader>

          {loadingDetail || !leadDetail ? (
            <Skeleton className="h-40 w-full" />
          ) : (
            <div className="min-w-0 space-y-4 text-sm">
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label className="text-xs">Status</Label>
                  <Select
                    value={leadDetail.current_status}
                    onValueChange={(val) =>
                      val &&
                      void updateLead.mutateAsync({
                        id: leadDetail.id,
                        payload: { current_status: val as LeadStatus },
                      })
                    }
                  >
                    <SelectTrigger className="w-full h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {LEAD_STATUS_OPTIONS.map((s) => (
                        <SelectItem key={s} value={s} className="text-xs">
                          {s}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Temperature</Label>
                  <Select
                    value={leadDetail.temperature}
                    onValueChange={(val) =>
                      val &&
                      void updateLead.mutateAsync({
                        id: leadDetail.id,
                        payload: { temperature: val as LeadTemperature },
                      })
                    }
                  >
                    <SelectTrigger className="w-full h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {LEAD_TEMPERATURE_OPTIONS.map((t) => (
                        <SelectItem key={t} value={t} className="text-xs">
                          {t}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <LeadMarketingPanel lead={leadDetail} />

              <div className="rounded-lg border bg-muted/30 p-3 space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold">
                  <Sparkles className="h-3.5 w-3.5 text-primary" />
                  AI Extracted Qualification
                </div>
                {leadDetail.qualification ? (
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <span className="text-muted-foreground">Service:</span>{" "}
                      <span className="font-medium">
                        {leadDetail.qualification.service_interest || "—"}
                      </span>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Timeline:</span>{" "}
                      <span className="font-medium">
                        {leadDetail.qualification.timeline || "—"}
                      </span>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Budget:</span>{" "}
                      <span className="font-medium">
                        {leadDetail.qualification.budget_min ||
                        leadDetail.qualification.budget_max
                          ? `${formatCurrency(
                              leadDetail.qualification.budget_min
                            )} – ${formatCurrency(
                              leadDetail.qualification.budget_max
                            )}`
                          : "—"}
                      </span>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Location:</span>{" "}
                      <span className="font-medium">
                        {leadDetail.qualification.city_or_location || "—"}
                      </span>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-muted-foreground">
                    No qualification details extracted yet.
                  </p>
                )}
              </div>

              {leadDetail.tags.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {leadDetail.tags.map((tag) => (
                    <Badge key={tag.id} variant="outline" className="text-xs">
                      {tag.name}
                    </Badge>
                  ))}
                </div>
              )}

              {/* Google Meet Scheduling */}
              <div className="min-w-0 rounded-lg border p-3 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold">
                    <Video className="h-3.5 w-3.5 text-primary" />
                    Google Meet Sessions
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 text-xs"
                    onClick={() => setOpenMeetDialog(true)}
                  >
                    <Calendar className="mr-1 h-3 w-3" />
                    Schedule Meet
                  </Button>
                </div>
                {!leadMeetings || leadMeetings.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No Google Meet scheduled yet.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {leadMeetings.map((m) => (
                      <div
                        key={m.id}
                        className="flex items-center justify-between gap-2 rounded border bg-muted/20 px-2.5 py-2 text-xs"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex items-center gap-1.5">
                            <span className="font-medium truncate">
                              {m.title}
                            </span>
                            <Badge variant="outline" className="shrink-0 text-[10px]">
                              {m.status}
                            </Badge>
                          </div>
                          <p className="text-[11px] text-muted-foreground">
                            {formatDateTime(m.start_time)} • {m.booked_by}
                          </p>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {m.meet_link && m.status === "SCHEDULED" && (
                            <Button asChild size="sm" variant="secondary" className="h-7 text-xs">
                              <a
                                href={m.meet_link}
                                target="_blank"
                                rel="noreferrer"
                              >
                                <ExternalLink className="mr-1 h-3 w-3" />
                                Join
                              </a>
                            </Button>
                          )}
                          {m.status === "SCHEDULED" && (
                            <Button
                              size="icon"
                              variant="ghost"
                              className="h-7 w-7 text-destructive"
                              title="Cancel meeting"
                              disabled={cancelMeeting.isPending}
                              onClick={() => void cancelMeeting.mutateAsync(m.id)}
                            >
                              <XCircle className="h-3.5 w-3.5" />
                            </Button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Delete Lead Confirmation Dialog */}
      <Dialog
        open={Boolean(confirmDeleteLead)}
        onOpenChange={(open) => !open && setConfirmDeleteLead(null)}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="text-destructive">Delete Lead</DialogTitle>
            <DialogDescription>
              Permanently delete{" "}
              <span className="font-medium text-foreground">
                {confirmDeleteLead?.label}
              </span>{" "}
              and all associated messages, qualification data, and
              scheduled meetings? This action cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setConfirmDeleteLead(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={deleteLead.isPending}
              onClick={async () => {
                if (!confirmDeleteLead) return;
                await deleteLead.mutateAsync(confirmDeleteLead.id);
                if (selectedLeadId === confirmDeleteLead.id) {
                  setSelectedLeadId(null);
                }
                setConfirmDeleteLead(null);
              }}
            >
              {deleteLead.isPending ? (
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
              ) : (
                <Trash2 className="mr-1.5 h-4 w-4" />
              )}
              Confirm Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {leadDetail && (
        <ScheduleMeetDialog
          open={openMeetDialog}
          onOpenChange={setOpenMeetDialog}
          leadId={leadDetail.id}
          leadName={
            leadDetail.name ||
            leadDetail.whatsapp_phone ||
            leadDetail.instagram_username
          }
          defaultTitle={
            leadDetail.qualification?.service_interest
              ? `${leadDetail.qualification.service_interest} Consultation — ${
                  leadDetail.name ||
                  leadDetail.whatsapp_phone ||
                  leadDetail.instagram_username ||
                  "Lead"
                }`
              : undefined
          }
        />
      )}
    </div>
  );
}
