import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, QUERY_KEYS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  Lead,
  LeadDetail,
  LeadStatus,
  LeadTemperature,
} from "@/types/api";

export interface LeadsFilter {
  status?: string;
  temperature?: string;
  search?: string;
  limit?: number;
  offset?: number;
}

export function useLeads(filters: LeadsFilter = {}) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: QUERY_KEYS.LEADS({
      ...filters,
      organization_id: activeOrgId,
    } as Record<string, unknown>),
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const params: Record<string, unknown> = {
        limit: filters.limit ?? 50,
        offset: filters.offset ?? 0,
        organization_id: activeOrgId,
      };
      if (filters.status && filters.status !== "ALL") params.status = filters.status;
      if (filters.temperature && filters.temperature !== "ALL")
        params.temperature = filters.temperature;
      if (filters.search?.trim()) params.search = filters.search.trim();

      const { data } = await apiClient.get<Lead[]>(API_ENDPOINTS.LEADS.LIST, {
        params,
      });
      return data;
    },
    // Leads are saved the moment a WhatsApp/Instagram message arrives, so poll to
    // surface new ones without a manual refresh (matches the Live Inbox cadence).
    refetchInterval: 10000,
    // Keep the current rows on screen while a refetch or new filter loads.
    placeholderData: (previous) => previous,
  });
}

export function useLeadDetail(leadId: string | null) {
  return useQuery({
    queryKey: QUERY_KEYS.LEAD_DETAIL(leadId ?? ""),
    enabled: Boolean(leadId),
    queryFn: async () => {
      const { data } = await apiClient.get<LeadDetail>(
        API_ENDPOINTS.LEADS.DETAIL(leadId!)
      );
      return data;
    },
  });
}

export function useUpdateLead() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      id,
      payload,
    }: {
      id: string;
      payload: {
        name?: string;
        email?: string;
        current_status?: LeadStatus;
        temperature?: LeadTemperature;
      };
    }) => {
      const { data } = await apiClient.patch<Lead>(
        API_ENDPOINTS.LEADS.UPDATE(id),
        payload
      );
      return data;
    },
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ["leads"] });
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.LEAD_DETAIL(updated.id),
      });
      toast.success("Lead updated");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDeleteLead() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      await apiClient.delete(API_ENDPOINTS.LEADS.DELETE(id));
      return id;
    },
    onSuccess: (deletedId) => {
      void queryClient.invalidateQueries({ queryKey: ["leads"] });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["meetings"] });
      queryClient.removeQueries({ queryKey: QUERY_KEYS.LEAD_DETAIL(deletedId) });
      toast.success("Lead deleted");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
