import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, QUERY_KEYS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";
import type {
  Permission,
  Role,
  RoleCreate,
  RoleUpdate,
} from "@/types/api";

export function usePermissions() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: QUERY_KEYS.PERMISSIONS(activeOrgId),
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<Permission[]>(
        API_ENDPOINTS.RBAC.PERMISSIONS,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
  });
}

export function useCreatePermission() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: {
      code: string;
      name: string;
      description?: string;
      category: string;
    }) => {
      const { data } = await apiClient.post<Permission>(
        API_ENDPOINTS.RBAC.PERMISSIONS,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (perm) => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.PERMISSIONS(activeOrgId),
      });
      toast.success(`Permission "${perm.code}" created`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useRoles() {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: QUERY_KEYS.ROLES(activeOrgId),
    enabled: Boolean(activeOrgId),
    queryFn: async () => {
      const { data } = await apiClient.get<Role[]>(API_ENDPOINTS.RBAC.ROLES, {
        params: { organization_id: activeOrgId },
      });
      return data;
    },
  });
}

export function useCreateRole() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: RoleCreate) => {
      const { data } = await apiClient.post<Role>(
        API_ENDPOINTS.RBAC.ROLES,
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (role) => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.ROLES(activeOrgId),
      });
      toast.success(`Role "${role.name}" created`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useUpdateRole() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      roleId,
      payload,
    }: {
      roleId: string;
      payload: RoleUpdate;
    }) => {
      const { data } = await apiClient.patch<Role>(
        API_ENDPOINTS.RBAC.ROLE_DETAIL(roleId),
        payload,
        { params: { organization_id: activeOrgId } }
      );
      return data;
    },
    onSuccess: (role) => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.ROLES(activeOrgId),
      });
      if (activeOrgId) {
        void queryClient.invalidateQueries({
          queryKey: QUERY_KEYS.ORG_MEMBERS(activeOrgId),
        });
      }
      toast.success(`Updated role "${role.name}"`);
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useDeleteRole() {
  const { activeOrgId } = useAuth();
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (roleId: string) => {
      await apiClient.delete(API_ENDPOINTS.RBAC.ROLE_DETAIL(roleId), {
        params: { organization_id: activeOrgId },
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.ROLES(activeOrgId),
      });
      toast.success("Role deleted");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}

export function useChangePassword() {
  const { refreshSession } = useAuth();

  return useMutation({
    mutationFn: async (payload: {
      current_password: string;
      new_password: string;
    }) => {
      const { data } = await apiClient.post<{
        success: boolean;
        message: string;
      }>(API_ENDPOINTS.AUTH.CHANGE_PASSWORD, payload);
      return data;
    },
    onSuccess: async () => {
      await refreshSession();
      toast.success("Password changed successfully");
    },
    onError: (err) => {
      toast.error(extractApiErrorMessage(err));
    },
  });
}
