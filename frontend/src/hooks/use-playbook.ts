import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, QUERY_KEYS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  PlaybookDraftUpdate,
  PlaybookResponse,
  PlaybookVersion,
  ValidationResultResponse,
} from "@/types/api";

export function usePlaybook() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: QUERY_KEYS.PLAYBOOK(activeOrgId),
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<PlaybookResponse>(
        API_ENDPOINTS.PLAYBOOK.GET,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function usePlaybookVersions() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: QUERY_KEYS.PLAYBOOK_VERSIONS(activeOrgId),
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<PlaybookVersion[]>(
        API_ENDPOINTS.PLAYBOOK.VERSIONS,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useSavePlaybookDraft() {
  const { activeOrgId, refreshSession } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: PlaybookDraftUpdate) => {
      const { data } = await apiClient.put<PlaybookVersion>(
        API_ENDPOINTS.PLAYBOOK.DRAFT,
        payload,
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.PLAYBOOK(activeOrgId),
      });
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.ORGANIZATIONS });
      void refreshSession();
      toast.success("Playbook draft saved");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useValidatePlaybook() {
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<ValidationResultResponse>(
        API_ENDPOINTS.PLAYBOOK.VALIDATE,
        null,
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function usePublishPlaybook() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<PlaybookVersion>(
        API_ENDPOINTS.PLAYBOOK.PUBLISH,
        null,
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onSuccess: (published) => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.PLAYBOOK(activeOrgId),
      });
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.PLAYBOOK_VERSIONS(activeOrgId),
      });
      toast.success(`Playbook v${published.version_number} published live!`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useRollbackPlaybook() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (versionId: string) => {
      const { data } = await apiClient.post<PlaybookVersion>(
        API_ENDPOINTS.PLAYBOOK.ROLLBACK(versionId),
        null,
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onSuccess: (rolledBack) => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.PLAYBOOK(activeOrgId),
      });
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.PLAYBOOK_VERSIONS(activeOrgId),
      });
      toast.success(`Rolled back to version ${rolledBack.version_number}`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
