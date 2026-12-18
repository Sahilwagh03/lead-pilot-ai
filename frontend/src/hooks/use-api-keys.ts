import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";

export interface OrgApiKeyStatus {
  provider: string;
  label: string;
  description: string;
  configured: boolean;
  key_hint: string | null;
  metadata: Record<string, unknown>;
  is_active: boolean;
  last_verified_at: string | null;
  using_platform_default: boolean;
}

export interface ApiKeyTestResult {
  provider: string;
  valid: boolean;
  message: string;
  verified_at: string | null;
}

export function useOrgApiKeys() {
  const { activeOrgId } = useAuth();
  return useQuery<OrgApiKeyStatus[]>({
    queryKey: ["org-api-keys", activeOrgId],
    queryFn: async () => {
      const { data } = await apiClient.get("/settings/api-keys", {
        params: activeOrgId ? { organization_id: activeOrgId } : undefined,
      });
      return data;
    },
    enabled: Boolean(activeOrgId),
  });
}

export function useSaveOrgApiKey() {
  const queryClient = useQueryClient();
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async ({
      provider,
      api_key,
      metadata,
    }: {
      provider: string;
      api_key?: string;
      metadata?: Record<string, unknown>;
    }) => {
      const { data } = await apiClient.put<OrgApiKeyStatus>(
        `/settings/api-keys/${provider}`,
        { api_key: api_key || undefined, metadata: metadata ?? {} },
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["org-api-keys", activeOrgId] });
      toast.success(`${data.label} key saved securely.`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDeleteOrgApiKey() {
  const queryClient = useQueryClient();
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async (provider: string) => {
      const { data } = await apiClient.delete<OrgApiKeyStatus>(
        `/settings/api-keys/${provider}`,
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["org-api-keys", activeOrgId] });
      toast.success(`${data.label} custom key removed.`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useTestOrgApiKey() {
  const queryClient = useQueryClient();
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async ({
      provider,
      api_key,
      model_name,
      base_url,
    }: {
      provider: string;
      api_key?: string;
      model_name?: string;
      base_url?: string;
    }) => {
      const { data } = await apiClient.post<ApiKeyTestResult>(
        `/settings/api-keys/${provider}/test`,
        {
          api_key: api_key || undefined,
          model_name: model_name || undefined,
          base_url: base_url || undefined,
        },
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["org-api-keys", activeOrgId] });
      if (res.valid) {
        toast.success(res.message);
      } else {
        toast.error(res.message);
      }
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
