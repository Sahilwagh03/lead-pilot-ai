"use client";

import { Bell, BellRing, Loader2, Send } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  useNotificationPreferences,
  useSendTestNotification,
  useUpdateNotificationPreferences,
} from "@/hooks/use-notifications";
import { usePushNotifications } from "@/hooks/use-push-notifications";

const NOTIFICATION_CATEGORIES: Array<{
  type: string;
  label: string;
  description: string;
}> = [
  {
    type: "HUMAN_HANDOFF",
    label: "Human Handoff Requests",
    description: "Urgent alerts when a lead requests a human agent",
  },
  {
    type: "INBOUND_MESSAGE",
    label: "Inbound Messages (Handoff)",
    description: "New WhatsApp/Instagram messages while in human mode",
  },
  {
    type: "LEAD_QUALIFIED",
    label: "Qualified Leads",
    description: "When the AI qualifies a high-intent lead",
  },
  {
    type: "LEAD_CREATED",
    label: "New Leads",
    description: "When a new lead starts a conversation",
  },
  {
    type: "MEETING_SCHEDULED",
    label: "Meetings",
    description: "Google Meet bookings and cancellations",
  },
  {
    type: "IMPORT_COMPLETED",
    label: "Imports & Broadcasts",
    description: "Completion and error summaries for background jobs",
  },
];

export function NotificationsCard() {
  const { data: prefs, isLoading } = useNotificationPreferences();
  const updatePrefs = useUpdateNotificationPreferences();
  const sendTest = useSendTestNotification();
  const {
    isSupported,
    hasVapidKey,
    permission,
    isSubscribed,
    isLoading: pushLoading,
    subscribe,
    unsubscribe,
  } = usePushNotifications();

  const muted = new Set(prefs?.muted_types ?? []);

  const toggleCategory = (type: string, enabled: boolean) => {
    const next = new Set(muted);
    if (enabled) {
      next.delete(type);
    } else {
      next.add(type);
    }
    updatePrefs.mutate(
      { muted_types: Array.from(next) },
      { onError: () => toast.error("Failed to update notification preferences") }
    );
  };

  const handleToggleBrowserPush = async (checked: boolean) => {
    if (checked) {
      const ok = await subscribe();
      if (ok) {
        updatePrefs.mutate({ push_enabled: true });
        toast.success("Browser & PWA push notifications enabled");
      } else if (permission === "denied") {
        toast.error("Notifications are blocked in your browser settings");
      } else {
        toast.error("Could not enable push notifications on this device");
      }
    } else {
      await unsubscribe();
      toast.success("Push notifications disabled on this device");
    }
  };

  const handleSendTest = () => {
    sendTest.mutate(undefined, {
      onSuccess: () => toast.success("Test notification sent"),
      onError: () => toast.error("Failed to send test notification"),
    });
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Bell className="size-5 text-primary" />
            <CardTitle>Notifications &amp; PWA Alerts</CardTitle>
          </div>
          {isSubscribed && (
            <Badge variant="secondary" className="text-xs">
              Push Active on Device
            </Badge>
          )}
        </div>
        <CardDescription>
          Control real-time in-app alerts, browser/PWA push notifications, and event categories.
        </CardDescription>
      </CardHeader>

      <CardContent className="space-y-6">
        {isLoading ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            Loading preferences...
          </div>
        ) : (
          <>
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-4 rounded-lg border p-3">
                <div className="space-y-0.5">
                  <Label className="text-sm font-medium">In-App Notifications</Label>
                  <p className="text-xs text-muted-foreground">
                    Live header bell updates and toast alerts while using the dashboard
                  </p>
                </div>
                <Switch
                  checked={prefs?.in_app_enabled ?? true}
                  disabled={updatePrefs.isPending}
                  onCheckedChange={(checked) =>
                    updatePrefs.mutate({ in_app_enabled: checked })
                  }
                />
              </div>

              <div className="flex items-center justify-between gap-4 rounded-lg border p-3">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <BellRing className="size-4 text-muted-foreground" />
                    <Label className="text-sm font-medium">
                      Device Web Push (PWA)
                    </Label>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {!isSupported
                      ? "Web Push is not supported in this browser."
                      : !hasVapidKey
                      ? "VAPID public key is not configured yet (NEXT_PUBLIC_VAPID_PUBLIC_KEY)."
                      : permission === "denied"
                      ? "Permission blocked in browser settings. Allow notifications to enable."
                      : "Receive OS-level alerts even when the browser or PWA is closed."}
                  </p>
                </div>
                <Switch
                  checked={isSubscribed && (prefs?.push_enabled ?? true)}
                  disabled={!isSupported || !hasVapidKey || permission === "denied" || pushLoading}
                  onCheckedChange={handleToggleBrowserPush}
                />
              </div>
            </div>

            <div className="space-y-3">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Event Categories
              </h4>
              <div className="divide-y rounded-lg border">
                {NOTIFICATION_CATEGORIES.map((cat) => {
                  const enabled = !muted.has(cat.type);
                  return (
                    <div
                      key={cat.type}
                      className="flex items-center justify-between gap-4 px-3 py-2.5"
                    >
                      <div className="space-y-0.5">
                        <Label className="text-sm font-medium">{cat.label}</Label>
                        <p className="text-xs text-muted-foreground">
                          {cat.description}
                        </p>
                      </div>
                      <Switch
                        checked={enabled}
                        disabled={updatePrefs.isPending}
                        onCheckedChange={(checked) =>
                          toggleCategory(cat.type, checked)
                        }
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          </>
        )}
      </CardContent>

      <CardFooter className="border-t pt-4 justify-end">
        <Button
          variant="outline"
          size="sm"
          onClick={handleSendTest}
          disabled={sendTest.isPending}
        >
          {sendTest.isPending ? (
            <Loader2 className="mr-2 size-4 animate-spin" />
          ) : (
            <Send className="mr-2 size-4" />
          )}
          Send Test Notification
        </Button>
      </CardFooter>
    </Card>
  );
}
