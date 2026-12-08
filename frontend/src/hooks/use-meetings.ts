import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  GoogleIntegrationStatus,
  LeadMeeting,
  ScheduleMeetingRequest,
} from "@/types/api";

export function useGoogleMeetStatus() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["integrations", "google", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<GoogleIntegrationStatus>(
        API_ENDPOINTS.INTEGRATIONS.GOOGLE_STATUS,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useConnectGoogleMeet() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.get<{ auth_url: string }>(
        API_ENDPOINTS.INTEGRATIONS.GOOGLE_CONNECT_URL,
        { params: { organization_id: activeOrgId } }
      );
      return data.auth_url;
    },
    onSuccess: (authUrl) => {
      const width = 520;
      const height = 640;
      const left = window.screenX + (window.outerWidth - width) / 2;
      const top = window.screenY + (window.outerHeight - height) / 2;
      const popup = window.open(
        authUrl,
        "google-meet-sso",
        `width=${width},height=${height},left=${left},top=${top},popup=yes`
      );
      if (!popup) {
        window.location.href = authUrl;
        return;
      }

      const handleMessage = (event: MessageEvent) => {
        if (event.data?.type === "GOOGLE_MEET_OAUTH") {
          window.removeEventListener("message", handleMessage);
          void queryClient.invalidateQueries({
            queryKey: ["integrations", "google", activeOrgId],
          });
          if (event.data.status === "connected") {
            toast.success("Google Calendar & Google Meet connected!");
          } else {
            toast.error("Failed to connect Google Calendar.");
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

export function useDisconnectGoogleMeet() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      await apiClient.delete(API_ENDPOINTS.INTEGRATIONS.GOOGLE_DISCONNECT, {
        params: { organization_id: activeOrgId },
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["integrations", "google", activeOrgId] });
      toast.success("Google Meet disconnected");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useAllMeetings() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["meetings", activeOrgId, "all"],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<LeadMeeting[]>(
        API_ENDPOINTS.MEETINGS.LIST,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useLeadMeetings(leadId: string | null | undefined) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["meetings", activeOrgId, leadId ?? "all"],
    enabled: Boolean(activeOrgId) && Boolean(leadId),
    queryFn: async () => {
      const { data } = await apiClient.get<LeadMeeting[]>(
        API_ENDPOINTS.MEETINGS.LIST,
        { params: { organization_id: activeOrgId, lead_id: leadId } }
      );
      return data;
    },
  });
}

export function useScheduleMeeting() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: ScheduleMeetingRequest) => {
      const { data } = await apiClient.post<LeadMeeting>(
        API_ENDPOINTS.MEETINGS.SCHEDULE,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (meeting) => {
      void queryClient.invalidateQueries({ queryKey: ["meetings", activeOrgId] });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      toast.success(
        meeting.meet_link
          ? "Google Meet scheduled!"
          : "Meeting scheduled!"
      );
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useCancelMeeting() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (meetingId: string) => {
      const { data } = await apiClient.post<LeadMeeting>(
        API_ENDPOINTS.MEETINGS.CANCEL(meetingId),
        undefined,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["meetings", activeOrgId] });
      toast.success("Meeting cancelled");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
