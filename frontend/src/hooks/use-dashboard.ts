import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, QUERY_KEYS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import type {
  AIUsageMetrics,
  DashboardOverview,
  GroupCount,
  WhatsAppUsage,
} from "@/types/api";

export function useDashboardOverview() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: [...QUERY_KEYS.DASHBOARD_OVERVIEW, activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<DashboardOverview>(
        API_ENDPOINTS.DASHBOARD.OVERVIEW,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useLeadStatusBreakdown() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: [...QUERY_KEYS.DASHBOARD_STATUS, activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<{ items: GroupCount[] }>(
        API_ENDPOINTS.DASHBOARD.LEAD_STATUS,
        { params: { organization_id: activeOrgId } }
      );
      return data.items;
    },
  });
}

export function useLeadTemperatureBreakdown() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: [...QUERY_KEYS.DASHBOARD_TEMPERATURE, activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<{ items: GroupCount[] }>(
        API_ENDPOINTS.DASHBOARD.LEAD_TEMPERATURE,
        { params: { organization_id: activeOrgId } }
      );
      return data.items;
    },
  });
}

export function useWhatsAppUsage() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: [...QUERY_KEYS.DASHBOARD_WHATSAPP_USAGE, activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<WhatsAppUsage>(
        API_ENDPOINTS.DASHBOARD.WHATSAPP_USAGE,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useAIUsageMetrics() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: [...QUERY_KEYS.DASHBOARD_AI_USAGE, activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<AIUsageMetrics>(
        API_ENDPOINTS.DASHBOARD.AI_USAGE,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}
