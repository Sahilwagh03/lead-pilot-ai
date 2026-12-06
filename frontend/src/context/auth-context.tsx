"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/axios";
import { API_ENDPOINTS, STORAGE_KEYS } from "@/constants";
import type {
  LoginPayload,
  Organization,
  RegisterPayload,
  TokenResponse,
  User,
} from "@/types/api";

interface AuthContextValue {
  user: User | null;
  organizations: Organization[];
  activeOrgId: string | null;
  activeOrganization: Organization | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  setActiveOrgId: (orgId: string) => void;
  login: (payload: LoginPayload) => Promise<void>;
  register: (payload: RegisterPayload) => Promise<void>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const queryClient = useQueryClient();

  const [user, setUser] = useState<User | null>(null);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [activeOrgId, setActiveOrgIdState] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const setActiveOrgId = useCallback((orgId: string) => {
    setActiveOrgIdState(orgId);
    if (typeof window !== "undefined") {
      localStorage.setItem(STORAGE_KEYS.ACTIVE_ORG_ID, orgId);
    }
  }, []);

  const clearSession = useCallback(() => {
    setUser(null);
    setOrganizations([]);
    setActiveOrgIdState(null);
    if (typeof window !== "undefined") {
      localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
      localStorage.removeItem(STORAGE_KEYS.REFRESH_TOKEN);
      localStorage.removeItem(STORAGE_KEYS.ACTIVE_ORG_ID);
    }
    queryClient.clear();
  }, [queryClient]);

  const refreshSession = useCallback(async () => {
    if (typeof window === "undefined") return;
    const token = localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN);
    if (!token) {
      setIsLoading(false);
      return;
    }

    try {
      const [meRes, orgsRes] = await Promise.all([
        apiClient.get<User>(API_ENDPOINTS.AUTH.ME),
        apiClient.get<Organization[]>(API_ENDPOINTS.ORGANIZATIONS.LIST),
      ]);
      setUser(meRes.data);
      setOrganizations(orgsRes.data);

      const savedOrgId = localStorage.getItem(STORAGE_KEYS.ACTIVE_ORG_ID);
      const validSaved = orgsRes.data.find((o) => o.id === savedOrgId);
      if (validSaved) {
        setActiveOrgIdState(validSaved.id);
      } else if (orgsRes.data.length > 0) {
        setActiveOrgId(orgsRes.data[0].id);
      }
    } catch {
      clearSession();
    } finally {
      setIsLoading(false);
    }
  }, [clearSession, setActiveOrgId]);

  useEffect(() => {
    void refreshSession();

    const handleUnauthorized = () => {
      clearSession();
      router.push("/login");
    };
    window.addEventListener("leadflow:unauthorized", handleUnauthorized);
    return () => {
      window.removeEventListener("leadflow:unauthorized", handleUnauthorized);
    };
  }, [refreshSession, clearSession, router]);

  const login = useCallback(
    async (payload: LoginPayload) => {
      const { data } = await apiClient.post<TokenResponse>(
        API_ENDPOINTS.AUTH.LOGIN,
        payload
      );
      queryClient.clear();
      localStorage.removeItem(STORAGE_KEYS.ACTIVE_ORG_ID);
      localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, data.access_token);
      localStorage.setItem(STORAGE_KEYS.REFRESH_TOKEN, data.refresh_token);
      await refreshSession();
      router.push("/dashboard");
    },
    [queryClient, refreshSession, router]
  );

  const register = useCallback(
    async (payload: RegisterPayload) => {
      const { data } = await apiClient.post<TokenResponse>(
        API_ENDPOINTS.AUTH.REGISTER,
        payload
      );
      queryClient.clear();
      localStorage.removeItem(STORAGE_KEYS.ACTIVE_ORG_ID);
      localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, data.access_token);
      localStorage.setItem(STORAGE_KEYS.REFRESH_TOKEN, data.refresh_token);
      await refreshSession();
      router.push("/dashboard/onboarding");
    },
    [queryClient, refreshSession, router]
  );

  const logout = useCallback(async () => {
    try {
      await apiClient.post(API_ENDPOINTS.AUTH.LOGOUT);
    } catch {
      // Ignore logout network error
    } finally {
      clearSession();
      router.push("/login");
    }
  }, [clearSession, router]);

  const activeOrganization = useMemo(
    () => organizations.find((o) => o.id === activeOrgId) ?? null,
    [organizations, activeOrgId]
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      organizations,
      activeOrgId,
      activeOrganization,
      isAuthenticated: Boolean(user),
      isLoading,
      setActiveOrgId,
      login,
      register,
      logout,
      refreshSession,
    }),
    [
      user,
      organizations,
      activeOrgId,
      activeOrganization,
      isLoading,
      setActiveOrgId,
      login,
      register,
      logout,
      refreshSession,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
