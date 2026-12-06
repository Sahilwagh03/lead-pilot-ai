import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, QUERY_KEYS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  Organization,
  OrganizationMember,
  OrganizationMemberCreate,
  OrganizationMemberUpdate,
  WhatsAppChannel,
} from "@/types/api";

export function useOrganizationChannels(orgId: string | null) {
  return useQuery({
    queryKey: QUERY_KEYS.CHANNELS(orgId ?? ""),
    enabled: Boolean(orgId),
    queryFn: async () => {
      const { data } = await apiClient.get<WhatsAppChannel[]>(
        API_ENDPOINTS.ORGANIZATIONS.CHANNELS(orgId!)
      );
      return data;
    },
  });
}

export function useCreateOrganization() {
  const { refreshSession, setActiveOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      name: string;
      slug: string;
      industry?: string;
      website?: string;
      owner_name?: string;
      owner_email?: string;
      owner_password?: string;
    }) => {
      const { data } = await apiClient.post<Organization>(
        API_ENDPOINTS.ORGANIZATIONS.CREATE,
        payload
      );
      return data;
    },
    onSuccess: async (org) => {
      await refreshSession();
      setActiveOrgId(org.id);
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.ORGANIZATIONS });
      toast.success(`Created organization "${org.name}"`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDeleteOrganization() {
  const { activeOrgId, refreshSession, logout } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (orgId: string) => {
      await apiClient.delete(API_ENDPOINTS.ORGANIZATIONS.DETAIL(orgId));
      return orgId;
    },
    onSuccess: async (deletedId) => {
      if (activeOrgId === deletedId && typeof window !== "undefined") {
        localStorage.removeItem("leadflow_active_org_id");
      }
      queryClient.clear();
      try {
        await refreshSession();
      } catch {
        await logout();
      }
      toast.success("Organization and all associated data deleted");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useUpdateOrganization(orgId: string | null) {
  const { refreshSession } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      name?: string;
      industry?: string;
      website?: string;
      timezone?: string;
      default_language?: string;
    }) => {
      const { data } = await apiClient.patch<Organization>(
        API_ENDPOINTS.ORGANIZATIONS.DETAIL(orgId!),
        payload
      );
      return data;
    },
    onSuccess: async () => {
      await refreshSession();
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.ORGANIZATIONS });
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.PLAYBOOK(orgId) });
      toast.success("Organization settings updated");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useRegisterChannel(orgId: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      phone_number_id: string;
      waba_id?: string;
      display_phone_number?: string;
    }) => {
      const { data } = await apiClient.post<WhatsAppChannel>(
        API_ENDPOINTS.ORGANIZATIONS.CHANNELS(orgId!),
        { ...payload, provider: "META_CLOUD" }
      );
      return data;
    },
    onSuccess: () => {
      if (orgId) {
        void queryClient.invalidateQueries({
          queryKey: QUERY_KEYS.CHANNELS(orgId),
        });
      }
      toast.success("WhatsApp channel registered");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useOrganizationMembers(orgId: string | null) {
  return useQuery({
    queryKey: QUERY_KEYS.ORG_MEMBERS(orgId ?? ""),
    enabled: Boolean(orgId),
    queryFn: async () => {
      const { data } = await apiClient.get<OrganizationMember[]>(
        API_ENDPOINTS.ORGANIZATIONS.MEMBERS(orgId!)
      );
      return data;
    },
  });
}

export function useAddOrganizationMember(orgId: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: OrganizationMemberCreate) => {
      const { data } = await apiClient.post<OrganizationMember>(
        API_ENDPOINTS.ORGANIZATIONS.MEMBERS(orgId!),
        payload
      );
      return data;
    },
    onSuccess: (member) => {
      if (orgId) {
        void queryClient.invalidateQueries({
          queryKey: QUERY_KEYS.ORG_MEMBERS(orgId),
        });
      }
      toast.success(`Added ${member.name} (${member.role})`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useUpdateOrganizationMember(orgId: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      userId,
      payload,
    }: {
      userId: string;
      payload: OrganizationMemberUpdate;
    }) => {
      const { data } = await apiClient.patch<OrganizationMember>(
        API_ENDPOINTS.ORGANIZATIONS.MEMBER_DETAIL(orgId!, userId),
        payload
      );
      return data;
    },
    onSuccess: () => {
      if (orgId) {
        void queryClient.invalidateQueries({
          queryKey: QUERY_KEYS.ORG_MEMBERS(orgId),
        });
      }
      toast.success("Member updated");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useRemoveOrganizationMember(orgId: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (userId: string) => {
      await apiClient.delete(
        API_ENDPOINTS.ORGANIZATIONS.MEMBER_DETAIL(orgId!, userId)
      );
    },
    onSuccess: () => {
      if (orgId) {
        void queryClient.invalidateQueries({
          queryKey: QUERY_KEYS.ORG_MEMBERS(orgId),
        });
      }
      toast.success("Member removed from organization");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
