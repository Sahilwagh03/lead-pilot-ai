import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";

export interface MetaDiscoveredNumber {
  waba_id: string;
  waba_name: string | null;
  phone_number_id: string;
  display_phone_number: string | null;
  verified_name: string | null;
  quality_rating: string | null;
  code_verification_status: string | null;
}

export interface MetaChannelSummary {
  id: string;
  phone_number_id: string;
  waba_id: string | null;
  display_phone_number: string | null;
  verified_name: string | null;
  quality_rating: string | null;
  status: string;
}

export interface MetaIntegrationStatus {
  connected: boolean;
  source: "database" | "env" | "none";
  oauth_enabled: boolean;
  redirect_uri?: string;
  phone_number_id: string | null;
  waba_id: string | null;
  display_phone_number: string | null;
  verified_name: string | null;
  quality_rating: string | null;
  status: string;
  has_access_token: boolean;
  masked_token: string | null;
  verify_token: string;
  has_app_secret: boolean;
  channels: MetaChannelSummary[];
}

export function useMetaStatus() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["integrations", "meta", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<MetaIntegrationStatus>(
        API_ENDPOINTS.INTEGRATIONS.META_STATUS,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useConnectMetaOAuth() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.get<{ auth_url: string }>(
        API_ENDPOINTS.INTEGRATIONS.META_CONNECT_URL,
        { params: { organization_id: activeOrgId } }
      );
      return data.auth_url;
    },
    onSuccess: (authUrl) => {
      const width = 560;
      const height = 680;
      const left = window.screenX + (window.outerWidth - width) / 2;
      const top = window.screenY + (window.outerHeight - height) / 2;
      const popup = window.open(
        authUrl,
        "meta-whatsapp-sso",
        `width=${width},height=${height},left=${left},top=${top},popup=yes`
      );
      if (!popup) {
        window.location.href = authUrl;
        return;
      }

      const handleMessage = (event: MessageEvent) => {
        if (event.data?.type === "META_WHATSAPP_OAUTH") {
          window.removeEventListener("message", handleMessage);
          void queryClient.invalidateQueries({
            queryKey: ["integrations", "meta", activeOrgId],
          });
          void queryClient.invalidateQueries({
            queryKey: ["organizations", activeOrgId, "channels"],
          });
          if (event.data.status === "connected") {
            toast.success("Meta WhatsApp Business connected!");
          } else {
            toast.error("Failed to connect Meta WhatsApp.");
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

export function useDiscoverMetaNumbers() {
  const { activeOrgId } = useAuth();
  return useMutation({
    mutationFn: async (payload: { access_token?: string; waba_id?: string }) => {
      const { data } = await apiClient.post<{ numbers: MetaDiscoveredNumber[] }>(
        API_ENDPOINTS.INTEGRATIONS.META_DISCOVER_NUMBERS,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data.numbers;
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useConnectMetaChannel() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: {
      access_token?: string;
      phone_number_id: string;
      waba_id?: string;
      display_phone_number?: string;
      verify_token?: string;
      app_secret?: string;
      subscribe_webhook?: boolean;
    }) => {
      const { data } = await apiClient.post<MetaIntegrationStatus>(
        API_ENDPOINTS.INTEGRATIONS.META_CONNECT,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "meta", activeOrgId],
      });
      void queryClient.invalidateQueries({
        queryKey: ["organizations", activeOrgId, "channels"],
      });
      toast.success("Meta WhatsApp number connected & activated!");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDisconnectMetaChannel() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      await apiClient.delete(API_ENDPOINTS.INTEGRATIONS.META_DISCONNECT, {
        params: { organization_id: activeOrgId },
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "meta", activeOrgId],
      });
      void queryClient.invalidateQueries({
        queryKey: ["organizations", activeOrgId, "channels"],
      });
      toast.success("Meta WhatsApp disconnected.");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useRemoveMetaChannel() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (phoneNumberId: string) => {
      await apiClient.delete(
        API_ENDPOINTS.INTEGRATIONS.META_REMOVE_CHANNEL(phoneNumberId),
        { params: { organization_id: activeOrgId } }
      );
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "meta", activeOrgId],
      });
      void queryClient.invalidateQueries({
        queryKey: ["organizations", activeOrgId, "channels"],
      });
      toast.success("WhatsApp number removed.");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export interface MetaTemplate {
  id: string;
  name: string;
  status: string;
  category: string;
  language: string;
  rejected_reason: string | null;
  header_format?: "NONE" | "TEXT" | "IMAGE" | "VIDEO" | "DOCUMENT";
  header_text: string | null;
  body_text: string;
  footer_text: string | null;
  buttons: Array<{ type: string; text: string; url?: string; phone_number?: string }>;
  variable_count: number;
}

export function useMetaTemplates() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["integrations", "meta", "templates", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<{ templates: MetaTemplate[] }>(
        API_ENDPOINTS.INTEGRATIONS.META_TEMPLATES,
        { params: { organization_id: activeOrgId } }
      );
      return data.templates;
    },
  });
}

export function useCreateMetaTemplate() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: {
      name: string;
      category: string;
      language: string;
      header_text?: string;
      body_text: string;
      footer_text?: string;
      body_examples?: string[];
      buttons?: Array<{ type: string; text: string; url?: string; phone_number?: string }>;
    }) => {
      const { data } = await apiClient.post(
        API_ENDPOINTS.INTEGRATIONS.META_TEMPLATES,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "meta", "templates", activeOrgId],
      });
      toast.success("Template submitted to Meta for approval!");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDeleteMetaTemplate() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => {
      await apiClient.delete(
        API_ENDPOINTS.INTEGRATIONS.META_TEMPLATE_DELETE(name),
        { params: { organization_id: activeOrgId } }
      );
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["integrations", "meta", "templates", activeOrgId],
      });
      toast.success("Template deleted from Meta.");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useSendMetaTestMessage() {
  const { activeOrgId } = useAuth();
  return useMutation({
    mutationFn: async (payload: { to_phone: string; message?: string }) => {
      const { data } = await apiClient.post(
        API_ENDPOINTS.INTEGRATIONS.META_TEST_MESSAGE,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      toast.success("Test WhatsApp message sent!");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
