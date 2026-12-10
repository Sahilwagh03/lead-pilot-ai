"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { BarChart3, Loader2, Megaphone, Pencil, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/messaging/status-badge";
import { type Broadcast, useBroadcastAction, useBroadcasts, useStartBroadcast } from "@/hooks/use-messaging";
import { formatRelativeTime } from "@/utils/formatters";

const pct = (a: number, b: number) => (b ? `${Math.round((a / b) * 100)}%` : "—");

/** The API only lets drafts and cancelled broadcasts be deleted; sent ones keep their history. */
const canDelete = (b: Broadcast) => b.status === "DRAFT" || b.status === "CANCELLED";

export default function BroadcastsPage() {
  const router = useRouter();
  const { data, isLoading } = useBroadcasts();
  const { start, isPending } = useStartBroadcast();
  const action = useBroadcastAction();
  // toDelete is kept after closing so the dialog text doesn't blank out during its fade-out.
  const [toDelete, setToDelete] = useState<Broadcast | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const askDelete = (b: Broadcast) => {
    setToDelete(b);
    setDeleteOpen(true);
  };

  const open = (b: Broadcast) => router.push(`/dashboard/broadcasts/view?id=${b.id}`);
  const confirmDelete = () =>
    toDelete && action.mutate({ id: toDelete.id, action: "delete" }, { onSuccess: () => setDeleteOpen(false) });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Broadcasts</h1>
          <p className="text-sm text-muted-foreground">
            Send an approved WhatsApp message to many customers at once: offers, festival wishes, new menu, reminders.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" asChild>
            <Link href="/dashboard/leads/import">Import leads</Link>
          </Button>
          <Button onClick={() => start()} disabled={isPending}>
            {isPending ? <Loader2 className="size-4 animate-spin" /> : <Plus className="size-4" />}
            New broadcast
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">All broadcasts</CardTitle>
          <CardDescription>Drafts, scheduled sends and results in one place.</CardDescription>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : !data?.length ? (
            <div className="flex flex-col items-center justify-center py-12 text-center">
              <Megaphone className="mb-3 h-10 w-10 text-muted-foreground/60" />
              <p className="text-sm font-medium">No broadcasts yet</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Import your customer list, then tell the AI what you want to announce.
              </p>
              <Button size="sm" className="mt-4" onClick={() => start()} disabled={isPending}>
                <Plus className="mr-1.5 h-4 w-4" />
                Create first broadcast
              </Button>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Sent</TableHead>
                  <TableHead className="text-right">Delivered</TableHead>
                  <TableHead className="text-right">Read</TableHead>
                  <TableHead className="text-right">Replied</TableHead>
                  <TableHead>Updated</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.map((b) => (
                  <TableRow key={b.id} className="cursor-pointer" onClick={() => open(b)}>
                    <TableCell className="max-w-md">
                      <div className="font-medium">{b.name}</div>
                      <div className="line-clamp-1 text-xs text-muted-foreground">
                        {b.template_snapshot?.name ?? "No template yet"}
                      </div>
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={b.status} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{b.sent_count}</TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">
                      {pct(b.delivered_count, b.sent_count)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">
                      {pct(b.read_count, b.sent_count)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{b.replied_count}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {formatRelativeTime(b.scheduled_at ?? b.created_at)}
                    </TableCell>
                    <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center gap-1">
                        <Button
                          size="icon"
                          variant="ghost"
                          onClick={() => open(b)}
                          title={b.status === "DRAFT" ? "Edit" : "View results"}
                        >
                          {b.status === "DRAFT" ? <Pencil className="h-4 w-4" /> : <BarChart3 className="h-4 w-4" />}
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="text-destructive hover:text-destructive"
                          disabled={!canDelete(b)}
                          onClick={() => askDelete(b)}
                          title={canDelete(b) ? "Delete" : "Sent broadcasts can't be deleted"}
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete “{toDelete?.name}”?</DialogTitle>
            <DialogDescription>This removes the {toDelete?.status === "DRAFT" ? "draft" : "broadcast"}. It can&apos;t be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button variant="destructive" onClick={confirmDelete} disabled={action.isPending}>
              {action.isPending && <Loader2 className="size-4 animate-spin" />}
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
