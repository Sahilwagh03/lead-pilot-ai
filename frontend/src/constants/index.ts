const RAW_API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

function resolveApiBaseUrl(): string {
  if (typeof window !== "undefined") {
    try {
      const url = new URL(RAW_API_BASE_URL);
      const isLocalApi =
        url.hostname === "localhost" || url.hostname === "127.0.0.1";
      const pageHost = window.location.hostname;
      const isLocalPage =
        pageHost === "localhost" || pageHost === "127.0.0.1";

      // When accessed from another device on the LAN (e.g. mobile at 192.168.x.x),
      // point API requests to the same host rather than the mobile device's localhost.
      if (isLocalApi && pageHost && !isLocalPage) {
        url.hostname = pageHost;
        return url.toString().replace(/\/$/, "");
      }
    } catch {
      // Fall back to raw URL if parsing fails
    }
  }
  return RAW_API_BASE_URL;
}

export const API_BASE_URL = resolveApiBaseUrl();

/**
 * Origin of the backend API (scheme + host + port), e.g. "https://api.example.com".
 * Used for URLs mounted at the API root (Meta webhooks) and to verify that popup
 * postMessage events really came from our backend's OAuth callback pages.
 */
export const API_ORIGIN = new URL(API_BASE_URL).origin;

/** Public webhook URLs to paste into the Meta App Dashboard (mounted at the API root). */
export const WEBHOOK_URLS = {
  WHATSAPP: `${API_ORIGIN}/webhooks/whatsapp`,
  INSTAGRAM: `${API_ORIGIN}/webhooks/instagram`,
} as const;

export const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME || "LeadFlow AI";

export const STORAGE_KEYS = {
  ACCESS_TOKEN: "leadflow_access_token",
  REFRESH_TOKEN: "leadflow_refresh_token",
  ACTIVE_ORG_ID: "leadflow_active_org_id",
} as const;

export const API_ENDPOINTS = {
  AUTH: {
    LOGIN: "/auth/login",
    REGISTER: "/auth/register",
    CHANGE_PASSWORD: "/auth/change-password",
    REFRESH: "/auth/refresh",
    LOGOUT: "/auth/logout",
    ME: "/auth/me",
  },
  RBAC: {
    PERMISSIONS: "/rbac/permissions",
    ROLES: "/rbac/roles",
    ROLE_DETAIL: (id: string) => `/rbac/roles/${id}`,
  },
  ORGANIZATIONS: {
    LIST: "/organizations",
    CREATE: "/organizations",
    DETAIL: (id: string) => `/organizations/${id}`,
    CHANNELS: (id: string) => `/organizations/${id}/channels`,
    MEMBERS: (id: string) => `/organizations/${id}/members`,
    MEMBER_DETAIL: (id: string, userId: string) =>
      `/organizations/${id}/members/${userId}`,
  },
  PLAYBOOK: {
    GET: "/playbook",
    DRAFT: "/playbook/draft",
    VALIDATE: "/playbook/validate",
    PUBLISH: "/playbook/publish",
    VERSIONS: "/playbook/versions",
    ROLLBACK: (versionId: string) => `/playbook/rollback/${versionId}`,
  },
  AGENT_SETUP: {
    EXTRACT: "/agent-setup/extract",
  },
  KNOWLEDGE: {
    LIST: "/knowledge",
    CREATE: "/knowledge",
    DETAIL: (id: string) => `/knowledge/${id}`,
  },
  KNOWLEDGE_IMPORT: {
    TEXT: "/knowledge/import/text",
    WEBSITE: "/knowledge/import/website",
    FILE: "/knowledge/import/file",
    PORTFOLIO: "/knowledge/import/portfolio",
    SOURCES: "/knowledge/import/sources",
    MARKDOWN: (sourceId: string) => `/knowledge/import/${sourceId}/markdown`,
    POPULATE_PLAYBOOK: (sourceId: string) => `/knowledge/import/${sourceId}/populate-playbook`,
  },
  CAMPAIGNS: {
    LIST: "/campaigns",
  },
  AGENTS: {
    LIST: "/agents",
    TEST_CHAT: "/agents/test-chat",
  },
  DASHBOARD: {
    OVERVIEW: "/dashboard/overview",
    LEAD_STATUS: "/dashboard/lead-status",
    LEAD_TEMPERATURE: "/dashboard/lead-temperature",
    AI_USAGE: "/dashboard/ai-usage",
    WHATSAPP_USAGE: "/dashboard/whatsapp-usage",
  },
  LEADS: {
    LIST: "/leads",
    DETAIL: (id: string) => `/leads/${id}`,
    UPDATE: (id: string) => `/leads/${id}`,
    DELETE: (id: string) => `/leads/${id}`,
  },
  CONVERSATIONS: {
    LIST: "/conversations",
    DETAIL: (id: string) => `/conversations/${id}`,
    MESSAGES: (id: string) => `/conversations/${id}/messages`,
    PAUSE_AI: (id: string) => `/conversations/${id}/pause-ai`,
    RESUME_AI: (id: string) => `/conversations/${id}/resume-ai`,
  },
  INTEGRATIONS: {
    GOOGLE_STATUS: "/integrations/google/status",
    GOOGLE_CONNECT_URL: "/integrations/google/connect-url",
    GOOGLE_DISCONNECT: "/integrations/google/disconnect",
    META_STATUS: "/integrations/meta/status",
    META_CONNECT_URL: "/integrations/meta/connect-url",
    META_DISCOVER_NUMBERS: "/integrations/meta/discover-numbers",
    META_CONNECT: "/integrations/meta/connect",
    META_DISCONNECT: "/integrations/meta/disconnect",
    META_REMOVE_CHANNEL: (phoneNumberId: string) =>
      `/integrations/meta/channels/${phoneNumberId}`,
    META_TEST_MESSAGE: "/integrations/meta/test-message",
    META_TEMPLATES: "/integrations/meta/templates",
    META_TEMPLATE_DELETE: (name: string) =>
      `/integrations/meta/templates/${name}`,
    INSTAGRAM_STATUS: "/integrations/instagram/status",
    INSTAGRAM_CONNECT_URL: "/integrations/instagram/connect-url",
    INSTAGRAM_CONNECT: "/integrations/instagram/connect",
    INSTAGRAM_SETTINGS: "/integrations/instagram/settings",
    INSTAGRAM_REFRESH_TOKEN: "/integrations/instagram/refresh-token",
    INSTAGRAM_SYNC_REQUESTS: "/integrations/instagram/sync-requests",
    INSTAGRAM_DISCONNECT: "/integrations/instagram/disconnect",
  },
  MEETINGS: {
    LIST: "/meetings",
    SCHEDULE: "/meetings",
    CANCEL: (id: string) => `/meetings/${id}/cancel`,
  },
  COPILOT: {
    SESSIONS: "/copilot/sessions",
    SESSION: (id: string) => `/copilot/sessions/${id}`,
    MESSAGES: (sessionId: string) => `/copilot/sessions/${sessionId}/messages`,
    PREVIEW: (proposalId: string) => `/copilot/proposals/${proposalId}/preview`,
    APPLY: (proposalId: string) => `/copilot/proposals/${proposalId}/apply`,
    DISCARD: (proposalId: string) => `/copilot/proposals/${proposalId}/discard`,
    UNDO: "/copilot/undo",
    DRAFT_STATUS: "/copilot/playbook/draft/status",
    VERSION_DIFF: (versionId: string) => `/copilot/playbook/versions/${versionId}/diff`,
  },
  NOTIFICATIONS: {
    LIST: "/notifications",
    UNREAD_COUNT: "/notifications/unread-count",
    MARK_READ: (id: string) => `/notifications/${id}/read`,
    MARK_ALL_READ: "/notifications/read-all",
    PUSH_SUBSCRIPTIONS: "/notifications/push-subscriptions",
    PREFERENCES: "/notifications/preferences",
    STREAM_TICKET: "/notifications/stream-ticket",
    STREAM: "/notifications/stream",
    TEST: "/notifications/test",
  },
} as const;

export const QUERY_KEYS = {
  ME: ["auth", "me"] as const,
  ORGANIZATIONS: ["organizations"] as const,
  CHANNELS: (orgId: string) => ["organizations", orgId, "channels"] as const,
  ORG_MEMBERS: (orgId: string) => ["organizations", orgId, "members"] as const,
  PERMISSIONS: (orgId?: string | null) =>
    ["rbac", "permissions", orgId ?? "default"] as const,
  ROLES: (orgId?: string | null) => ["rbac", "roles", orgId ?? "default"] as const,
  PLAYBOOK: (orgId?: string | null) => ["playbook", orgId ?? "default"] as const,
  PLAYBOOK_VERSIONS: (orgId?: string | null) =>
    ["playbook", "versions", orgId ?? "default"] as const,
  DASHBOARD_OVERVIEW: ["dashboard", "overview"] as const,
  DASHBOARD_STATUS: ["dashboard", "lead-status"] as const,
  DASHBOARD_TEMPERATURE: ["dashboard", "lead-temperature"] as const,
  DASHBOARD_AI_USAGE: ["dashboard", "ai-usage"] as const,
  DASHBOARD_WHATSAPP_USAGE: ["dashboard", "whatsapp-usage"] as const,
  LEADS: (filters?: Record<string, unknown>) => ["leads", filters ?? {}] as const,
  LEAD_DETAIL: (id: string) => ["leads", id] as const,
  CONVERSATIONS: (filters?: Record<string, unknown>) =>
    ["conversations", filters ?? {}] as const,
  CONVERSATION_MESSAGES: (id: string) => ["conversations", id, "messages"] as const,
  NOTIFICATIONS: (orgId?: string | null) =>
    ["notifications", orgId ?? "default"] as const,
  NOTIFICATION_UNREAD_COUNT: (orgId?: string | null) =>
    ["notifications", "unread-count", orgId ?? "default"] as const,
  NOTIFICATION_PREFERENCES: (orgId?: string | null) =>
    ["notifications", "preferences", orgId ?? "default"] as const,
} as const;

export const LEAD_STATUS_OPTIONS = [
  "NEW",
  "AI_ENGAGED",
  "QUALIFYING",
  "QUALIFIED",
  "FOLLOW_UP_REQUIRED",
  "HUMAN_HANDOFF",
  "CONVERTED",
  "LOST",
  "SPAM",
] as const;

export const LEAD_TEMPERATURE_OPTIONS = [
  "HOT",
  "WARM",
  "COLD",
  "UNCLASSIFIED",
] as const;

export const CONVERSATION_MODE_OPTIONS = [
  "AI_ACTIVE",
  "HUMAN_ACTIVE",
  "AI_PAUSED",
] as const;

export const ORGANIZATION_ROLE_OPTIONS = [
  "OWNER",
  "ADMIN",
  "MANAGER",
  "AGENT",
] as const;

/**
 * Same-origin channel the OAuth completion page uses to tell the dashboard a popup
 * login finished. Needed when the provider's Cross-Origin-Opener-Policy (e.g.
 * business.facebook.com) severs window.opener, so postMessage can't reach us.
 */
export const OAUTH_BROADCAST_CHANNEL = "leadpilot-oauth";
