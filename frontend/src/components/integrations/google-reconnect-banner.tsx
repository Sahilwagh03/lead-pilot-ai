"use client";

import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useConnectGoogleMeet, useGoogleMeetStatus } from "@/hooks/use-meetings";

export function GoogleReconnectBanner() {
  const { data: status } = useGoogleMeetStatus();
  const connectGoogle = useConnectGoogleMeet();

  if (!status?.needs_reconnect) {
    return null;
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-sm">
      <div className="flex items-center gap-2.5 text-amber-900 dark:text-amber-200">
        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
        <span>
          Google Calendar authorization expired. Leads requesting meetings will be handed off to your team until reconnected.
        </span>
      </div>
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="border-amber-500/50 hover:bg-amber-500/20"
        disabled={connectGoogle.isPending}
        onClick={() => connectGoogle.mutate()}
      >
        {connectGoogle.isPending ? (
          <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
        ) : (
          <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
        )}
        Reconnect Google Calendar
      </Button>
    </div>
  );
}
