import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  KnowledgeSourceResponse,
  PlainLanguageExtractResponse,
  TestChatRequest,
  TestChatResponse,
} from "@/types/api";

export function useExtractFromDescription() {
  return useMutation({
    mutationFn: async (description: string) => {
      const { data } = await apiClient.post<PlainLanguageExtractResponse>(
        API_ENDPOINTS.AGENT_SETUP.EXTRACT,
        { description }
      );
      return data;
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useImportWebsite() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      url: string;
      title?: string;
      max_pages?: number;
      max_depth?: number;
      auto_populate_playbook?: boolean;
    }) => {
      const { data } = await apiClient.post<KnowledgeSourceResponse>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.WEBSITE,
        payload,
        {
          params: activeOrgId ? { organization_id: activeOrgId } : undefined,
          timeout: 90000,
        }
      );
      return data;
    },
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["playbook"] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "sources"] });
      const pages =
        typeof res.source_metadata?.pages_count === "number"
          ? res.source_metadata.pages_count
          : 1;
      const sync = res.source_metadata?.playbook_sync as
        | { services_added?: number; policies_added?: number; status?: string }
        | undefined;
      if (sync?.status === "completed") {
        toast.success(
          `Crawled ${pages} page(s) & synced ${sync.services_added ?? 0} service(s), ${sync.policies_added ?? 0} FAQ/policy item(s) to Playbook`
        );
      } else {
        toast.success(`Crawled ${pages} page(s) & generated ${res.original_filename ?? "Markdown"}`);
      }
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function usePopulatePlaybookFromSource() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (sourceId: string) => {
      const { data } = await apiClient.post<KnowledgeSourceResponse>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.POPULATE_PLAYBOOK(sourceId),
        undefined,
        {
          params: activeOrgId ? { organization_id: activeOrgId } : undefined,
          timeout: 60000,
        }
      );
      return data;
    },
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["playbook"] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "sources"] });
      const sync = res.source_metadata?.playbook_sync as
        | { services_added?: number; policies_added?: number }
        | undefined;
      toast.success(
        `Playbook updated: +${sync?.services_added ?? 0} service(s), +${sync?.policies_added ?? 0} FAQ/policy item(s)`
      );
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useImportPortfolioDrive() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      url: string;
      title?: string;
      service_name?: string;
      notes?: string;
      auto_populate_playbook?: boolean;
    }) => {
      const { data } = await apiClient.post<KnowledgeSourceResponse>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.PORTFOLIO,
        payload,
        {
          params: activeOrgId ? { organization_id: activeOrgId } : undefined,
          timeout: 60000,
        }
      );
      return data;
    },
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["playbook"] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "sources"] });
      toast.success(`Processed & added "${res.title}" to Portfolio`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useKnowledgeSources() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["knowledge", "sources", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<KnowledgeSourceResponse[]>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.SOURCES,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useImportText() {
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async (payload: { title: string; content: string }) => {
      const { data } = await apiClient.post<KnowledgeSourceResponse>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.TEXT,
        payload,
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onSuccess: (res) => {
      toast.success(`Imported text: ${res.title}`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useImportFile() {
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      const { data } = await apiClient.post<KnowledgeSourceResponse>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.FILE,
        formData,
        {
          params: activeOrgId ? { organization_id: activeOrgId } : undefined,
          headers: { "Content-Type": "multipart/form-data" },
        }
      );
      return data;
    },
    onSuccess: (res) => {
      toast.success(`Uploaded & extracted: ${res.title}`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useTestChat() {
  const { activeOrgId } = useAuth();

  return useMutation({
    mutationFn: async (payload: TestChatRequest) => {
      const { data } = await apiClient.post<TestChatResponse>(
        API_ENDPOINTS.AGENTS.TEST_CHAT,
        payload,
        { params: activeOrgId ? { organization_id: activeOrgId } : undefined }
      );
      return data;
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
