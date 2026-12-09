import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, API_ORIGIN, OAUTH_BROADCAST_CHANNEL } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type { InstagramIntegrationStatus } from "@/types/api";

export function useInstagramStatus() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["integrations", "instagram", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<InstagramIntegrationStatus>(
        API_ENDPOINTS.INTEGRATIONS.INSTAGRAM_STATUS,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

/** Cleanup for the in-flight Instagram login popup, so only one listener ever exists. */
let stopActiveInstagramOAuth: (() => void) | null = null;
const INSTAGRAM_OAUTH_TOAST_ID = "instagram-oauth-result";

/** Origin of the OAuth redirect_uri in a Meta login URL; falls back to the API origin. */
function getRedirectOrigin(authUrl: string): string {
  try {
    const redirectUri = new URL(authUrl).searchParams.get("redirect_uri");
    if (redirectUri) return new URL(redirectUri).origin;
  } catch {
    // Malformed URL: fall through to the default.
  }
  return API_ORIGIN;
}

export function useConnectInstagramOAuth() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.get<{ auth_url: string }>(
        API_ENDPOINTS.INTEGRATIONS.INSTAGRAM_CONNECT_URL,
        { params: { organization_id: activeOrgId } }
      );
      return data.auth_url;
    },
    onSuccess: (authUrl) => {
      const width = 520;
      const height = 660;
      const left = window.screenX + (window.outerWidth - width) / 2;
      const top = window.screenY + (window.outerHeight - height) / 2;
      const popup = window.open(
        authUrl,
        "instagram-business-oauth",
        `width=${width},height=${height},left=${left},top=${top},popup=yes`
      );
      if (!popup) {
        window.location.href = authUrl;
        return;
      }

      // Two ways the result can arrive:
      // 1. postMessage from the backend callback page, when window.opener survived.
      // 2. BroadcastChannel from /oauth/complete, when Meta's business.facebook.com
      //    hop (Cross-Origin-Opener-Policy) cut window.opener.
      // The callback page runs on whatever host INSTAGRAM_REDIRECT_URI points at
      // (e.g. an ngrok or API domain), which can differ from API_BASE_URL. Read it
      // from the login URL itself so the origin check always matches.
      const callbackOrigin = getRedirectOrigin(authUrl);

      // A previous attempt that never finished (closed popup, "App not active")
      // would still be listening and fire a second toast, so drop it first.
      stopActiveInstagramOAuth?.();

      let channel: BroadcastChannel | null = null;
      let handled = false;

      const cleanup = () => {
        window.removeEventListener("message", handleMessage);
        channel?.close();
        channel = null;
        window.clearTimeout(timeoutId);
        if (stopActiveInstagramOAuth === cleanup) stopActiveInstagramOAuth = null;
      };
      stopActiveInstagramOAuth = cleanup;

      const finish = (status: string, message?: string) => {
        if (handled) return;
        handled = true;
        cleanup();
        try {
          popup.close();
        } catch {
          // Opener link already severed; the popup closes itself.
        }
        void queryClient.invalidateQueries({
          queryKey: ["integrations", "instagram", activeOrgId],
        });
        // Fixed id: even if a result were delivered twice, sonner shows one toast.
        if (status === "connected") {
          toast.success(message || "Instagram account connected!", {
            id: INSTAGRAM_OAUTH_TOAST_ID,
          });
        } else {
          toast.error(message || "Failed to connect Instagram.", {
            id: INSTAGRAM_OAUTH_TOAST_ID,
          });
        }
      };

      function handleMessage(event: MessageEvent) {
        // Only trust results posted by our backend's callback page.
        if (event.origin !== callbackOrigin) return;
        if (event.data?.type === "INSTAGRAM_OAUTH") {
          finish(event.data.status, event.data.message);
        }
      }
      window.addEventListener("message", handleMessage);

      try {
        channel = new BroadcastChannel(OAUTH_BROADCAST_CHANNEL);
        channel.onmessage = (event: MessageEvent) => {
          if (
            event.data?.type === "OAUTH_RESULT" &&
            event.data.provider === "instagram"
          ) {
            finish(event.data.status, event.data.message);
          }
        };
      } catch {
        channel = null;
      }

      // Stop listening if the user abandons the login.
      // cleanup() only runs asynchronously (a later message or click), after this is set.
      const timeoutId = window.setTimeout(cleanup, 15 * 60 * 1000);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useConnectInstagramToken() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      access_token: string;
      auto_reply_requests?: boolean;
    }) => {
      const { data } = await apiClient.post<InstagramIntegrationStatus>(
        API_ENDPOINTS.INTEGRATIONS.INSTAGRAM_CONNECT,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "instagram", activeOrgId],
      });
      toast.success("Instagram Business account connected!");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useUpdateInstagramSettings() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (auto_reply_requests: boolean) => {
      const { data } = await apiClient.patch<InstagramIntegrationStatus>(
        API_ENDPOINTS.INTEGRATIONS.INSTAGRAM_SETTINGS,
        { auto_reply_requests },
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "instagram", activeOrgId],
      });
      toast.success("Instagram settings updated");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useRefreshInstagramToken() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<InstagramIntegrationStatus>(
        API_ENDPOINTS.INTEGRATIONS.INSTAGRAM_REFRESH_TOKEN,
        undefined,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "instagram", activeOrgId],
      });
      toast.success("Instagram 60-day token refreshed");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useSyncInstagramRequests() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<{ synced: number }>(
        API_ENDPOINTS.INTEGRATIONS.INSTAGRAM_SYNC_REQUESTS,
        undefined,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      void queryClient.invalidateQueries({ queryKey: ["leads"] });
      toast.success(
        res.synced > 0
          ? `Synced ${res.synced} Instagram Message Request(s)`
          : "No new Instagram Message Requests found"
      );
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDisconnectInstagram() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      await apiClient.delete(API_ENDPOINTS.INTEGRATIONS.INSTAGRAM_DISCONNECT, {
        params: { organization_id: activeOrgId },
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "instagram", activeOrgId],
      });
      toast.success("Instagram account disconnected");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
