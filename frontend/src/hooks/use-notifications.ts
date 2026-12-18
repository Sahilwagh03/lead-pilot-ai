"use client";

import { useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_BASE_URL, API_ENDPOINTS, QUERY_KEYS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import type {
  NotificationItem,
  NotificationListResponse,
  NotificationPreferences,
  NotificationPreferencesUpdate,
  StreamTicketResponse,
  UnreadCountResponse,
} from "@/types/api";

export function useNotifications(options?: {
  unreadOnly?: boolean;
  type?: string | null;
  limit?: number;
}) {
  const { isAuthenticated, activeOrgId } = useAuth();
  const unreadOnly = options?.unreadOnly ?? false;
  const type = options?.type ?? null;
  const limit = options?.limit ?? 30;

  return useQuery<NotificationListResponse>({
    queryKey: [...QUERY_KEYS.NOTIFICATIONS(activeOrgId), { unreadOnly, type, limit }],
    queryFn: async () => {
      const { data } = await apiClient.get<NotificationListResponse>(
        API_ENDPOINTS.NOTIFICATIONS.LIST,
        {
          params: {
            organization_id: activeOrgId || undefined,
            unread_only: unreadOnly || undefined,
            type: type || undefined,
            limit,
          },
        }
      );
      return data;
    },
    enabled: isAuthenticated,
    staleTime: 15_000,
  });
}

export function useUnreadNotificationCount() {
  const { isAuthenticated, activeOrgId } = useAuth();

  return useQuery<UnreadCountResponse>({
    queryKey: QUERY_KEYS.NOTIFICATION_UNREAD_COUNT(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<UnreadCountResponse>(
        API_ENDPOINTS.NOTIFICATIONS.UNREAD_COUNT,
        {
          params: { organization_id: activeOrgId || undefined },
        }
      );
      return data;
    },
    enabled: isAuthenticated,
    staleTime: 15_000,
  });
}

export function useMarkNotificationRead() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (notificationId: string) => {
      const { data } = await apiClient.patch<NotificationItem>(
        API_ENDPOINTS.NOTIFICATIONS.MARK_READ(notificationId),
        null,
        { params: { organization_id: activeOrgId || undefined } }
      );
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.NOTIFICATIONS(activeOrgId) });
      queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.NOTIFICATION_UNREAD_COUNT(activeOrgId),
      });
    },
  });
}

export function useMarkAllNotificationsRead() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<{ updated_count: number }>(
        API_ENDPOINTS.NOTIFICATIONS.MARK_ALL_READ,
        null,
        { params: { organization_id: activeOrgId || undefined } }
      );
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.NOTIFICATIONS(activeOrgId) });
      queryClient.setQueryData<UnreadCountResponse>(
        QUERY_KEYS.NOTIFICATION_UNREAD_COUNT(activeOrgId),
        { unread_count: 0 }
      );
    },
  });
}

export function useNotificationPreferences() {
  const { isAuthenticated, activeOrgId } = useAuth();

  return useQuery<NotificationPreferences>({
    queryKey: QUERY_KEYS.NOTIFICATION_PREFERENCES(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<NotificationPreferences>(
        API_ENDPOINTS.NOTIFICATIONS.PREFERENCES,
        { params: { organization_id: activeOrgId || undefined } }
      );
      return data;
    },
    enabled: isAuthenticated,
  });
}

export function useUpdateNotificationPreferences() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: NotificationPreferencesUpdate) => {
      const { data } = await apiClient.put<NotificationPreferences>(
        API_ENDPOINTS.NOTIFICATIONS.PREFERENCES,
        payload,
        { params: { organization_id: activeOrgId || undefined } }
      );
      return data;
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(
        QUERY_KEYS.NOTIFICATION_PREFERENCES(activeOrgId),
        updated
      );
    },
  });
}

export function useSendTestNotification() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post(API_ENDPOINTS.NOTIFICATIONS.TEST, null, {
        params: { organization_id: activeOrgId || undefined },
      });
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.NOTIFICATIONS(activeOrgId) });
      queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.NOTIFICATION_UNREAD_COUNT(activeOrgId),
      });
    },
  });
}

export function useNotificationStream() {
  const { isAuthenticated, activeOrgId } = useAuth();
  const queryClient = useQueryClient();
  const router = useRouter();
  const retryAttemptRef = useRef(0);

  useEffect(() => {
    if (!isAuthenticated) return;

    let cancelled = false;
    let eventSource: EventSource | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = async () => {
      if (cancelled) return;
      try {
        const { data } = await apiClient.post<StreamTicketResponse>(
          API_ENDPOINTS.NOTIFICATIONS.STREAM_TICKET,
          null,
          { params: { organization_id: activeOrgId || undefined } }
        );
        if (cancelled) return;

        const streamUrl = `${API_BASE_URL}${API_ENDPOINTS.NOTIFICATIONS.STREAM}?ticket=${encodeURIComponent(
          data.ticket
        )}`;
        eventSource = new EventSource(streamUrl);

        eventSource.onopen = () => {
          retryAttemptRef.current = 0;
        };

        eventSource.addEventListener("notification", (event: MessageEvent) => {
          try {
            const notif = JSON.parse(event.data) as NotificationItem;

            queryClient.setQueryData<UnreadCountResponse>(
              QUERY_KEYS.NOTIFICATION_UNREAD_COUNT(activeOrgId),
              (prev) => ({ unread_count: (prev?.unread_count ?? 0) + 1 })
            );
            queryClient.invalidateQueries({
              queryKey: QUERY_KEYS.NOTIFICATIONS(activeOrgId),
            });

            if (notif.entity_type === "lead" || notif.entity_type === "conversation") {
              queryClient.invalidateQueries({ queryKey: ["leads"] });
              queryClient.invalidateQueries({ queryKey: ["conversations"] });
            } else if (notif.entity_type === "meeting") {
              queryClient.invalidateQueries({ queryKey: ["meetings"] });
            }

            const showToast =
              notif.priority === "URGENT" || notif.type === "HUMAN_HANDOFF"
                ? toast.warning
                : toast.info;

            showToast(notif.title, {
              description: notif.body,
              action: notif.action_url
                ? {
                    label: "View",
                    onClick: () => router.push(notif.action_url!),
                  }
                : undefined,
            });
          } catch {
            // Ignore malformed SSE frames
          }
        });

        eventSource.onerror = () => {
          eventSource?.close();
          eventSource = null;
          if (cancelled) return;

          const delay = Math.min(30_000, 1000 * 2 ** retryAttemptRef.current);
          retryAttemptRef.current += 1;
          reconnectTimer = setTimeout(connect, delay);
        };
      } catch {
        if (cancelled) return;
        const delay = Math.min(30_000, 1000 * 2 ** retryAttemptRef.current);
        retryAttemptRef.current += 1;
        reconnectTimer = setTimeout(connect, delay);
      }
    };

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      eventSource?.close();
    };
  }, [isAuthenticated, activeOrgId, queryClient, router]);
}
