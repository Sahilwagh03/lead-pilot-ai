"use client";

import { useState } from "react";
import {
  CheckCircle2,
  Copy,
  KeyRound,
  Loader2,
  RefreshCw,
  Save,
  Unlink,
} from "lucide-react";

function InstagramLogo({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <defs>
        <radialGradient id="ig-official-grad" cx="30%" cy="107%" r="150%">
          <stop offset="0%" stopColor="#fdf497" />
          <stop offset="5%" stopColor="#fdf497" />
          <stop offset="45%" stopColor="#fd5949" />
          <stop offset="60%" stopColor="#d6249f" />
          <stop offset="90%" stopColor="#285AEB" />
        </radialGradient>
      </defs>
      <rect width="24" height="24" rx="6" fill="url(#ig-official-grad)" />
      <rect
        x="4.75"
        y="4.75"
        width="14.5"
        height="14.5"
        rx="4.25"
        fill="none"
        stroke="#ffffff"
        strokeWidth="1.75"
      />
      <circle
        cx="12"
        cy="12"
        r="3.4"
        fill="none"
        stroke="#ffffff"
        strokeWidth="1.75"
      />
      <circle cx="16.6" cy="7.4" r="1.05" fill="#ffffff" />
    </svg>
  );
}

function InstagramOutlineIcon({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <rect width="20" height="20" x="2" y="2" rx="5" ry="5" />
      <path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z" />
      <line x1="17.5" x2="17.51" y1="6.5" y2="6.5" />
    </svg>
  );
}
import { toast } from "sonner";
import {
  useConnectInstagramOAuth,
  useConnectInstagramToken,
  useDisconnectInstagram,
  useInstagramStatus,
  useRefreshInstagramToken,
  useSyncInstagramRequests,
  useUpdateInstagramSettings,
} from "@/hooks/use-instagram";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";

export function InstagramConnectorCard() {
  const { data: igStatus, isLoading } = useInstagramStatus();
  const connectOAuth = useConnectInstagramOAuth();
  const connectToken = useConnectInstagramToken();
  const updateSettings = useUpdateInstagramSettings();
  const refreshToken = useRefreshInstagramToken();
  const syncRequests = useSyncInstagramRequests();
  const disconnect = useDisconnectInstagram();

  const [showManualToken, setShowManualToken] = useState(false);
  const [accessToken, setAccessToken] = useState("");

  const account = igStatus?.account;

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
        <div className="space-y-1">
          <CardTitle className="text-base flex items-center gap-2">
            <InstagramLogo className="h-6 w-6 shrink-0" />
            Instagram Business (DMs &amp; Requests)
          </CardTitle>
          <CardDescription>
            Separate Instagram Business Login connector — reply to DMs and
            Message Requests with your AI agent without requiring a Facebook
            Page link.
          </CardDescription>
        </div>

        {isLoading ? (
          <Skeleton className="h-6 w-24" />
        ) : igStatus?.connected ? (
          <Badge
            variant="outline"
            className="bg-emerald-500/15 text-emerald-600 border-emerald-500/30 dark:text-emerald-300 shrink-0"
          >
            <CheckCircle2 className="mr-1 h-3 w-3" />
            Connected
          </Badge>
        ) : (
          <Badge variant="secondary" className="shrink-0">
            Not Connected
          </Badge>
        )}
      </CardHeader>

      <CardContent className="space-y-4">
        {igStatus?.connected && account ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-muted/30 p-3">
              <div>
                <p className="text-sm font-medium">
                  {account.username ? `@${account.username}` : account.instagram_account_id}
                  {account.name ? ` (${account.name})` : ""}
                </p>
                <p className="text-xs text-muted-foreground">
                  Account ID: <span className="font-mono">{account.instagram_account_id}</span>
                  {account.token_expires_at &&
                    ` • Token expires ${new Date(account.token_expires_at).toLocaleDateString()}`}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={syncRequests.isPending}
                  onClick={() => syncRequests.mutate()}
                >
                  {syncRequests.isPending ? (
                    <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                  )}
                  Sync Requests
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={refreshToken.isPending}
                  onClick={() => refreshToken.mutate()}
                >
                  {refreshToken.isPending ? (
                    <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                  )}
                  Refresh Token
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="text-destructive hover:text-destructive"
                  disabled={disconnect.isPending}
                  onClick={() => disconnect.mutate()}
                >
                  {disconnect.isPending ? (
                    <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Unlink className="mr-1.5 h-3.5 w-3.5" />
                  )}
                  Disconnect
                </Button>
              </div>
            </div>

            <div className="flex items-center justify-between rounded-lg border p-3">
              <div>
                <Label className="text-sm">Auto-reply to Message Requests</Label>
                <p className="text-xs text-muted-foreground">
                  Automatically respond to new DMs landing in your Instagram
                  Requests folder using your published AI playbook.
                </p>
              </div>
              <Switch
                checked={account.auto_reply_requests}
                disabled={updateSettings.isPending}
                onCheckedChange={(checked) => updateSettings.mutate(checked)}
              />
            </div>

            <div className="grid gap-2 sm:grid-cols-2 text-xs">
              <div className="flex items-center justify-between gap-2 rounded bg-muted/40 px-2.5 py-1.5">
                <span className="text-muted-foreground truncate">
                  Webhook:{" "}
                  <span className="font-mono text-foreground">
                    /webhooks/instagram
                  </span>
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-6 w-6 shrink-0"
                  onClick={() => {
                    const url = `${window.location.origin.replace(":3000", ":8000")}/webhooks/instagram`;
                    void navigator.clipboard.writeText(url);
                    toast.success("Instagram webhook URL copied");
                  }}
                >
                  <Copy className="h-3 w-3" />
                </Button>
              </div>
              <div className="flex items-center justify-between gap-2 rounded bg-muted/40 px-2.5 py-1.5">
                <span className="text-muted-foreground truncate">
                  Verify Token:{" "}
                  <span className="font-mono text-foreground">
                    {igStatus.verify_token}
                  </span>
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-6 w-6 shrink-0"
                  onClick={() => {
                    void navigator.clipboard.writeText(igStatus.verify_token);
                    toast.success("Verify token copied");
                  }}
                >
                  <Copy className="h-3 w-3" />
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-3 rounded-lg border bg-muted/30 p-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="space-y-1">
                <p className="text-sm font-medium">
                  Sign in to connect Instagram DMs &amp; Message Requests
                </p>
                <p className="text-xs text-muted-foreground">
                  Authorize this workspace to receive Instagram DMs &amp;
                  Requests and reply automatically with your AI playbook.
                </p>
              </div>
              <Button
                type="button"
                variant="outline"
                className="text-zinc-900 dark:text-white shrink-0"
                disabled={connectOAuth.isPending || igStatus?.oauth_enabled === false}
                onClick={() => connectOAuth.mutate()}
              >
                {connectOAuth.isPending ? (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                ) : (
                  <InstagramLogo className="mr-2 h-4 w-4" />
                )}
                Continue with Instagram
              </Button>
            </div>

            <div className="flex items-center justify-between pt-2 border-t">
              <button
                type="button"
                onClick={() => setShowManualToken((v) => !v)}
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors"
              >
                <KeyRound className="h-3.5 w-3.5" />
                {showManualToken ? "Hide access token form" : "Or connect with an access token"}
              </button>
            </div>

            {showManualToken && (
              <div className="space-y-3 rounded-lg border bg-background/50 p-3">
                <div className="space-y-1.5">
                  <Label className="text-xs">Instagram Business Access Token</Label>
                  <Input
                    type="password"
                    value={accessToken}
                    onChange={(e) => setAccessToken(e.target.value)}
                    placeholder="EAA... or IGQVJ..."
                  />
                </div>
                <div className="flex justify-end">
                  <Button
                    type="button"
                    size="sm"
                    disabled={connectToken.isPending || accessToken.trim().length < 10}
                    onClick={async () => {
                      await connectToken.mutateAsync({
                        access_token: accessToken.trim(),
                        auto_reply_requests: true,
                      });
                      setAccessToken("");
                      setShowManualToken(false);
                    }}
                  >
                    {connectToken.isPending ? (
                      <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Save className="mr-1.5 h-3.5 w-3.5" />
                    )}
                    Save &amp; Connect
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
