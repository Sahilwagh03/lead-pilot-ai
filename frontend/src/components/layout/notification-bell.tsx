"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Bell,
  BellRing,
  Calendar,
  CheckCheck,
  MessageSquare,
  Sparkles,
  Upload,
  UserCheck,
  UserPlus,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotifications,
  useUnreadNotificationCount,
} from "@/hooks/use-notifications";
import { usePushNotifications } from "@/hooks/use-push-notifications";
import { cn } from "@/lib/utils";
import type { NotificationItem } from "@/types/api";

function formatRelativeTime(iso: string): string {
  const diffSec = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 1000));
  if (diffSec < 60) return "just now";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function getNotificationIcon(type: string) {
  switch (type) {
    case "HUMAN_HANDOFF":
      return <AlertTriangle className="size-4 text-amber-500 shrink-0" />;
    case "INBOUND_MESSAGE":
      return <MessageSquare className="size-4 text-blue-500 shrink-0" />;
    case "LEAD_CREATED":
      return <UserPlus className="size-4 text-emerald-500 shrink-0" />;
    case "LEAD_QUALIFIED":
      return <UserCheck className="size-4 text-emerald-500 shrink-0" />;
    case "MEETING_SCHEDULED":
    case "MEETING_CANCELLED":
      return <Calendar className="size-4 text-violet-500 shrink-0" />;
    case "IMPORT_COMPLETED":
    case "BROADCAST_COMPLETED":
      return <Upload className="size-4 text-sky-500 shrink-0" />;
    default:
      return <Sparkles className="size-4 text-muted-foreground shrink-0" />;
  }
}

export function NotificationBell() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"all" | "unread" | "handoffs">("all");

  const { data: unreadData } = useUnreadNotificationCount();
  const unreadCount = unreadData?.unread_count ?? 0;

  const { data: listData, isLoading } = useNotifications({
    unreadOnly: tab === "unread",
    type: tab === "handoffs" ? "HUMAN_HANDOFF" : null,
    limit: 25,
  });
  const markRead = useMarkNotificationRead();
  const markAllRead = useMarkAllNotificationsRead();
  const { isSupported, hasVapidKey, permission, isSubscribed, subscribe, isLoading: pushLoading } =
    usePushNotifications();

  const items = listData?.items ?? [];

  const handleItemClick = (item: NotificationItem) => {
    if (!item.is_read) {
      markRead.mutate(item.id);
    }
    setOpen(false);
    if (item.action_url) {
      router.push(item.action_url);
    }
  };

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="relative"
          title="Notifications"
          aria-label="Notifications"
        >
          <Bell className="size-4" />
          {unreadCount > 0 && (
            <span className="absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-semibold text-destructive-foreground">
              {unreadCount > 99 ? "99+" : unreadCount}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="end" className="w-[380px] p-0">
        <div className="flex items-center justify-between border-b px-3 py-2.5">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold">Notifications</span>
            {unreadCount > 0 && (
              <Badge variant="secondary" className="text-[11px] px-1.5 py-0">
                {unreadCount} new
              </Badge>
            )}
          </div>
          {unreadCount > 0 && (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs text-muted-foreground hover:text-foreground"
              onClick={() => markAllRead.mutate()}
              disabled={markAllRead.isPending}
            >
              <CheckCheck className="mr-1 size-3.5" />
              Mark all read
            </Button>
          )}
        </div>

        {isSupported && hasVapidKey && permission === "default" && !isSubscribed && (
          <div className="flex items-center justify-between gap-2 border-b bg-muted/40 px-3 py-2 text-xs">
            <div className="flex items-center gap-2 text-muted-foreground">
              <BellRing className="size-3.5 text-primary shrink-0" />
              <span>Get alerts when the app is closed</span>
            </div>
            <Button
              size="sm"
              variant="secondary"
              className="h-6 px-2 text-[11px]"
              onClick={() => subscribe()}
              disabled={pushLoading}
            >
              Enable Push
            </Button>
          </div>
        )}

        <div className="border-b px-3 py-1.5">
          <Tabs value={tab} onValueChange={(v) => setTab(v as typeof tab)}>
            <TabsList className="grid w-full grid-cols-3 h-8">
              <TabsTrigger value="all" className="text-xs">
                All
              </TabsTrigger>
              <TabsTrigger value="unread" className="text-xs">
                Unread
              </TabsTrigger>
              <TabsTrigger value="handoffs" className="text-xs">
                Handoffs
              </TabsTrigger>
            </TabsList>
          </Tabs>
        </div>

        <ScrollArea className="h-[340px]">
          {isLoading ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Loading notifications...
            </div>
          ) : items.length === 0 ? (
            <div className="p-8 text-center text-xs text-muted-foreground">
              No notifications here yet.
            </div>
          ) : (
            <div className="divide-y">
              {items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleItemClick(item)}
                  className={cn(
                    "flex w-full items-start gap-3 px-3 py-2.5 text-left transition-colors hover:bg-muted/60",
                    !item.is_read && "bg-primary/5"
                  )}
                >
                  <div className="mt-0.5">{getNotificationIcon(item.type)}</div>
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex items-center justify-between gap-2">
                      <p
                        className={cn(
                          "truncate text-xs",
                          !item.is_read ? "font-semibold" : "font-medium"
                        )}
                      >
                        {item.title}
                      </p>
                      <span className="shrink-0 text-[10px] text-muted-foreground">
                        {formatRelativeTime(item.created_at)}
                      </span>
                    </div>
                    <p className="line-clamp-2 text-xs text-muted-foreground">
                      {item.body}
                    </p>
                  </div>
                  {!item.is_read && (
                    <span className="mt-1.5 size-2 shrink-0 rounded-full bg-primary" />
                  )}
                </button>
              ))}
            </div>
          )}
        </ScrollArea>

        <div className="border-t px-3 py-2 text-right">
          <Button
            variant="ghost"
            size="sm"
            className="h-7 text-xs text-muted-foreground"
            onClick={() => {
              setOpen(false);
              router.push("/dashboard/settings");
            }}
          >
            Notification settings
          </Button>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
