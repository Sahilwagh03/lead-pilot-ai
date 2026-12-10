import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import type { CampaignAttribution } from "@/types/api";

export function useCampaignAttributions(limit = 100, offset = 0) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["campaigns", "attributions", activeOrgId, limit, offset],
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<CampaignAttribution[]>(
        API_ENDPOINTS.CAMPAIGNS.LIST,
        { params: { organization_id: activeOrgId, limit, offset } }
      );
      return data;
    },
  });
}
