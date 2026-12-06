import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, QUERY_KEYS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type { Conversation, Message } from "@/types/api";

export function useConversations(mode?: string) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: QUERY_KEYS.CONVERSATIONS({ mode, organization_id: activeOrgId }),
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const params: Record<string, unknown> = {
        limit: 50,
        organization_id: activeOrgId,
      };
      if (mode && mode !== "ALL") params.mode = mode;
      const { data } = await apiClient.get<Conversation[]>(
        API_ENDPOINTS.CONVERSATIONS.LIST,
        { params }
      );
      return data;
    },
    refetchInterval: 10000,
  });
}

export function useConversationMessages(conversationId: string | null) {
  return useQuery({
    queryKey: QUERY_KEYS.CONVERSATION_MESSAGES(conversationId ?? ""),
    enabled: Boolean(conversationId),
    queryFn: async () => {
      const { data } = await apiClient.get<Message[]>(
        API_ENDPOINTS.CONVERSATIONS.MESSAGES(conversationId!),
        { params: { limit: 100 } }
      );
      return data;
    },
    refetchInterval: 5000,
  });
}

export function useSendManualMessage() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      conversationId,
      content,
      templateName,
      templateLanguage,
      templateVariables,
    }: {
      conversationId: string;
      content: string;
      templateName?: string;
      templateLanguage?: string;
      templateVariables?: string[];
    }) => {
      const { data } = await apiClient.post<Message>(
        API_ENDPOINTS.CONVERSATIONS.MESSAGES(conversationId),
        {
          content,
          template_name: templateName,
          template_language: templateLanguage,
          template_variables: templateVariables,
        }
      );
      return data;
    },
    onSuccess: (_, variables) => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.CONVERSATION_MESSAGES(variables.conversationId),
      });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function usePauseAI() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (conversationId: string) => {
      const { data } = await apiClient.post<Conversation>(
        API_ENDPOINTS.CONVERSATIONS.PAUSE_AI(conversationId),
        {}
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      toast.success("AI paused — human agent active");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useResumeAI() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (conversationId: string) => {
      const { data } = await apiClient.post<Conversation>(
        API_ENDPOINTS.CONVERSATIONS.RESUME_AI(conversationId)
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      toast.success("AI assistant resumed");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
