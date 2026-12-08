import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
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

      const handleMessage = (event: MessageEvent) => {
        if (event.data?.type === "INSTAGRAM_OAUTH") {
          window.removeEventListener("message", handleMessage);
          void queryClient.invalidateQueries({
            queryKey: ["integrations", "instagram", activeOrgId],
          });
          if (event.data.status === "connected") {
            toast.success(event.data.message || "Instagram account connected!");
          } else {
            toast.error(event.data.message || "Failed to connect Instagram.");
          }
        }
      };
      window.addEventListener("message", handleMessage);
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
