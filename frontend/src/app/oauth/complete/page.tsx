"use client";

import { Suspense, use, useEffect } from "react";
import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { OAUTH_BROADCAST_CHANNEL } from "@/constants";

type SearchParams = { [key: string]: string | string[] | undefined };

function first(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

/**
 * Landing page for OAuth popups whose link to the opener was cut (window.opener === null),
 * e.g. Meta Unified Login passing through business.facebook.com.
 *
 * It tells the dashboard tab about the result over a same-origin BroadcastChannel and
 * closes itself. If it can't close (it was a full-page redirect, not a popup), it sends
 * the user back to Settings instead.
 */
export default function OAuthCompletePage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  // searchParams is request-time data, so it must be read inside a Suspense boundary.
  return (
    <Suspense
      fallback={
        <main className="flex min-h-screen items-center justify-center bg-background p-6">
          <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
        </main>
      }
    >
      <OAuthResult searchParams={searchParams} />
    </Suspense>
  );
}

function OAuthResult({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const query = use(searchParams);
  const provider = first(query.provider) || "integration";
  const status = first(query.status) || "error";
  const message = first(query.message);
  const connected = status === "connected";

  useEffect(() => {
    try {
      const channel = new BroadcastChannel(OAUTH_BROADCAST_CHANNEL);
      channel.postMessage({ type: "OAUTH_RESULT", provider, status, message });
      channel.close();
    } catch {
      // BroadcastChannel unsupported: the Settings redirect below still shows the result.
    }

    window.close();

    // Still open: not a script-opened popup. Go to Settings in this tab instead.
    const timer = window.setTimeout(() => {
      window.location.replace(
        `/dashboard/settings?${encodeURIComponent(provider)}=${encodeURIComponent(status)}`
      );
    }, 800);
    return () => window.clearTimeout(timer);
  }, [provider, status, message]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-background p-6">
      <div className="max-w-sm space-y-3 text-center">
        {connected ? (
          <CheckCircle2 className="mx-auto h-8 w-8 text-emerald-500" />
        ) : (
          <XCircle className="mx-auto h-8 w-8 text-destructive" />
        )}
        <h1 className="text-lg font-semibold">
          {connected ? "Connected" : "Connection failed"}
        </h1>
        {message && <p className="text-sm text-muted-foreground">{message}</p>}
        <p className="text-xs text-muted-foreground">You can close this window.</p>
      </div>
    </main>
  );
}
