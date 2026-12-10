import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  KnowledgeCreateRequest,
  KnowledgeEntry,
  KnowledgeSource,
  KnowledgeUpdateRequest,
} from "@/types/api";

export interface KnowledgeFilters {
  category?: string;
  language?: string;
  search?: string;
}

export function useKnowledgeEntries(filters: KnowledgeFilters = {}) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["knowledge", "entries", activeOrgId, filters],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<KnowledgeEntry[]>(
        API_ENDPOINTS.KNOWLEDGE.LIST,
        {
          params: {
            organization_id: activeOrgId,
            category: filters.category || undefined,
            language: filters.language || undefined,
            search: filters.search || undefined,
            limit: 100,
          },
        }
      );
      return data;
    },
  });
}

export function useCreateKnowledgeEntry() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: KnowledgeCreateRequest) => {
      const { data } = await apiClient.post<KnowledgeEntry>(
        API_ENDPOINTS.KNOWLEDGE.CREATE,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "entries"] });
      toast.success("Knowledge entry created");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useUpdateKnowledgeEntry() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      id,
      payload,
    }: {
      id: string;
      payload: KnowledgeUpdateRequest;
    }) => {
      const { data } = await apiClient.patch<KnowledgeEntry>(
        API_ENDPOINTS.KNOWLEDGE.DETAIL(id),
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "entries"] });
      toast.success("Knowledge entry updated");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDeleteKnowledgeEntry() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      await apiClient.delete(API_ENDPOINTS.KNOWLEDGE.DETAIL(id), {
        params: { organization_id: activeOrgId },
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "entries"] });
      toast.success("Knowledge entry deleted");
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
      const { data } = await apiClient.get<KnowledgeSource[]>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.SOURCES,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useImportKnowledgeText() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: { title: string; content: string }) => {
      const { data } = await apiClient.post<KnowledgeSource>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.TEXT,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "sources", activeOrgId] });
      if (data.duplicate) {
        toast.info("Already imported — this content is identical to an existing source.");
      } else {
        toast.success("Text knowledge imported");
      }
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useImportKnowledgeWebsite() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      title?: string;
      url: string;
      max_pages?: number;
      max_depth?: number;
      auto_populate_playbook?: boolean;
    }) => {
      const { data } = await apiClient.post<KnowledgeSource>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.WEBSITE,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "sources", activeOrgId] });
      if (data.duplicate) {
        toast.info("Already imported — this content is identical to an existing source.");
      } else {
        toast.success("Website crawled and imported");
      }
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useImportKnowledgeFile() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      const { data } = await apiClient.post<KnowledgeSource>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.FILE,
        formData,
        {
          params: { organization_id: activeOrgId },
          headers: { "Content-Type": "multipart/form-data" },
        }
      );
      return data;
    },
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "sources", activeOrgId] });
      if (data.duplicate) {
        toast.info("Already imported — this content is identical to an existing source.");
      } else {
        toast.success("Document imported");
      }
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export async function downloadKnowledgeSourceMarkdown(
  sourceId: string,
  organizationId: string | null,
  filenameFallback = "knowledge.md"
) {
  const response = await apiClient.get<Blob>(
    API_ENDPOINTS.KNOWLEDGE_IMPORT.MARKDOWN(sourceId),
    {
      params: { organization_id: organizationId },
      responseType: "blob",
    }
  );
  const url = URL.createObjectURL(response.data);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filenameFallback.endsWith(".md")
    ? filenameFallback
    : `${filenameFallback}.md`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function useDeleteKnowledgeSource() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (sourceId: string) => {
      await apiClient.delete(
        `/api/v1/knowledge/import/${sourceId}`,
        { params: { organization_id: activeOrgId } }
      );
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "sources", activeOrgId] });
      toast.success("Knowledge source deleted. Content already in your playbook stays until you edit it.");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
