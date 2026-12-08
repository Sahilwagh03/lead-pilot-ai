import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS } from "@/constants";
import type { CampaignAttribution } from "@/types/api";

export function useCampaignAttributions(limit = 100, offset = 0) {
  return useQuery({
    queryKey: ["campaigns", "attributions", limit, offset],
    queryFn: async () => {
      const { data } = await apiClient.get<CampaignAttribution[]>(
        API_ENDPOINTS.CAMPAIGNS.LIST,
        { params: { limit, offset } }
      );
      return data;
    },
  });
}
