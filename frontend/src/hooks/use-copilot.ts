import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  CopilotMessageResponse,
  CopilotPreviewResponse,
  CopilotProposal,
  CopilotSession,
  DraftStatusResponse,
  VersionDiffResponse,
} from "@/types/api";

export function useCopilotDraftStatus() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["copilot", "draft-status", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<DraftStatusResponse>(
        API_ENDPOINTS.COPILOT.DRAFT_STATUS,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    refetchOnWindowFocus: true,
  });
}

export function useCreateCopilotSession() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<CopilotSession>(
        API_ENDPOINTS.COPILOT.SESSIONS,
        {},
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["copilot", "sessions", activeOrgId] });
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useCopilotSession(sessionId: string | null) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["copilot", "session", sessionId, activeOrgId],
    enabled: Boolean(sessionId) && Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<CopilotSession>(
        API_ENDPOINTS.COPILOT.SESSION(sessionId!),
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useSendCopilotMessage() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      sessionId,
      content,
    }: {
      sessionId: string;
      content: string;
    }) => {
      const { data } = await apiClient.post<CopilotMessageResponse>(
        API_ENDPOINTS.COPILOT.MESSAGES(sessionId),
        { content },
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({
        queryKey: ["copilot", "session", variables.sessionId, activeOrgId],
      });
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function usePreviewProposal() {
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async ({
      proposalId,
      message,
      history,
    }: {
      proposalId: string;
      message: string;
      history?: Array<{ role: string; content: string }>;
    }) => {
      const { data } = await apiClient.post<CopilotPreviewResponse>(
        API_ENDPOINTS.COPILOT.PREVIEW(proposalId),
        { message, history: history ?? [] },
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useApplyProposal() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (proposalId: string) => {
      const { data } = await apiClient.post<{
        status: string;
        new_version_id: string;
        version_number: number;
        summary: string;
      }>(
        API_ENDPOINTS.COPILOT.APPLY(proposalId),
        {},
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (data) => {
      toast.success(`Applied: ${data.summary} (v${data.version_number})`);
      void queryClient.invalidateQueries({ queryKey: ["playbook"] });
      void queryClient.invalidateQueries({ queryKey: ["copilot"] });
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDiscardProposal() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (proposalId: string) => {
      const { data } = await apiClient.post<CopilotProposal>(
        API_ENDPOINTS.COPILOT.DISCARD(proposalId),
        {},
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      toast.info("Proposal discarded.");
      void queryClient.invalidateQueries({ queryKey: ["copilot"] });
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useUndoCopilotChange() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<{
        status: string;
        active_version_id: string;
        version_number: number;
      }>(
        API_ENDPOINTS.COPILOT.UNDO,
        {},
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (data) => {
      toast.success(`Rolled back to v${data.version_number}`);
      void queryClient.invalidateQueries({ queryKey: ["playbook"] });
      void queryClient.invalidateQueries({ queryKey: ["copilot"] });
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useVersionDiff(versionId: string | null) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["copilot", "diff", versionId, activeOrgId],
    enabled: Boolean(versionId) && Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<VersionDiffResponse>(
        API_ENDPOINTS.COPILOT.VERSION_DIFF(versionId!),
        { params: { organization_id: activeOrgId, against: "parent" } }
      );
      return data;
    },
  });
}
