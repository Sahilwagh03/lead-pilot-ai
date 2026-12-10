import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { apiClient } from "@/lib/axios";
import { useAuth } from "@/context/auth-context";
import { extractApiErrorMessage } from "@/utils/formatters";

// ── Types ────────────────────────────────────────────────────────────────────

export interface MessagingSettings {
  timezone: string;
  quiet_hours_enabled: boolean;
  quiet_hours_start: string;
  quiet_hours_end: string;
  send_rate_per_second: number;
  daily_broadcast_cap: number;
  marketing_frequency_cap_count: number;
  marketing_frequency_cap_days: number;
  opt_out_keywords: string[];
  opt_out_confirmation_text: string;
  opt_in_keywords: string[];
  test_recipients: string[];
  default_reply_handling: "AI" | "HUMAN";
}

export interface MediaAsset {
  id: string;
  kind: "IMAGE" | "VIDEO" | "DOCUMENT";
  file_name: string;
  mime_type: string;
  size_bytes: number;
  width?: number | null;
  height?: number | null;
  created_at: string;
}

export interface CustomField {
  key: string;
  label: string;
  field_type: "TEXT" | "NUMBER" | "DATE" | "BOOLEAN";
}

export interface Tag {
  id: string;
  name: string;
  color?: string;
  category?: string;
}

export type ImportTarget =
  | "name" | "first_name" | "last_name" | "whatsapp_phone" | "email" | "tag" | "custom_field" | "ignore";

export interface MappingColumn {
  column_index: number;
  target: ImportTarget;
  custom_key?: string | null;
  custom_label?: string | null;
  field_type?: CustomField["field_type"] | null;
  confidence?: number;
  reason?: string;
}

export interface LeadImport {
  id: string;
  source_type: "FILE" | "URL" | "TEXT";
  /** The user's name for this list, set when the import runs. Older imports have none. */
  name: string | null;
  file_name: string | null;
  source_url: string | null;
  file_kind: string;
  status: "PARSING" | "NEEDS_MAPPING" | "READY" | "IMPORTING" | "COMPLETED" | "FAILED" | "CANCELLED";
  headers: string[];
  column_mapping: MappingColumn[];
  ai_suggestions: { notes?: string[]; used_ai?: boolean; default_country_code?: string } | null;
  default_country_code: string;
  duplicate_policy: string;
  tags_to_apply: string[];
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  duplicate_rows: number;
  existing_rows: number;
  created_count: number;
  updated_count: number;
  import_tag_id: string | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface ImportRow {
  row_number: number;
  raw: string[];
  normalized: { name?: string; whatsapp_phone?: string; custom?: Record<string, unknown>; tags?: string[] } | null;
  status: string;
  errors: string[] | null;
}

export type VariableItem = { source: string; value?: string; key?: string; fallback?: string };
export type VariableMapping = Record<string, VariableItem>;

export interface TemplateSnapshot {
  name: string;
  language: string;
  category?: string;
  header_format?: string | null;
  header_text?: string | null;
  body_text: string;
  footer_text?: string | null;
}

export interface AudienceFilter {
  tag_ids_any?: string[];
  tag_ids_exclude?: string[];
  statuses?: string[];
  temperatures?: string[];
  sources?: string[];
  import_ids?: string[];
  never_messaged?: boolean;
  last_customer_message_after?: string;
  custom?: Array<{ key: string; op: string; value?: string }>;
  include_converted?: boolean;
}

export interface AudienceSummary {
  matched: number;
  opted_out: number;
  no_consent: number;
  sendable: number;
  sample: Array<{ id: string; name: string | null; phone: string; custom_fields: Record<string, unknown> }>;
}

export interface Broadcast {
  id: string;
  name: string;
  description: string | null;
  status: "DRAFT" | "SCHEDULED" | "SENDING" | "PAUSED" | "COMPLETED" | "CANCELLED" | "FAILED";
  audience_filter: AudienceFilter;
  template_snapshot: TemplateSnapshot | null;
  variable_mapping: VariableMapping;
  header_media: { asset_id?: string; link?: string } | null;
  reply_handling: "AI" | "HUMAN";
  ignore_quiet_hours: boolean;
  scheduled_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  paused_reason: string | null;
  total_recipients: number;
  skipped_count: number;
  sent_count: number;
  delivered_count: number;
  read_count: number;
  replied_count: number;
  failed_count: number;
  created_at: string;
}

export interface BroadcastRecipient {
  id: string;
  lead_id: string;
  name: string | null;
  phone: string;
  status: string;
  skip_reason: string | null;
  error_title: string | null;
  sent_at: string | null;
  read_at: string | null;
  replied_at: string | null;
  conversation_id: string | null;
}

export interface AutomationStep {
  id?: string;
  delay_minutes: number;
  message_kind: "TEXT" | "TEMPLATE" | "TEXT_OR_TEMPLATE";
  text_body?: string | null;
  template_name?: string | null;
  template_language?: string | null;
  template_snapshot?: TemplateSnapshot | null;
  variable_mapping: VariableMapping;
  header_media?: { asset_id?: string } | null;
  skip_if_window_closed: boolean;
}

export interface AutomationSequence {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  trigger_type: "NO_REPLY" | "MEETING_BOOKED" | "STATUS_CHANGED" | "MANUAL" | "CUSTOM_DATE";
  trigger_config: Record<string, unknown>;
  entry_filter: AudienceFilter;
  exit_rules: { on_reply?: boolean; on_statuses?: string[]; on_meeting_booked?: boolean };
  ignore_quiet_hours: boolean;
  enrolled_count: number;
  completed_count: number;
  cancelled_count: number;
  replied_count: number;
  steps: AutomationStep[];
  created_at: string;
}

// ── Helpers ──────────────────────────────────────────────────────────────────

function useOrgQuery<T>(key: unknown[], url: string | null, opts: { refetchInterval?: number | false } = {}) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: [...key, activeOrgId],
    enabled: Boolean(activeOrgId && url),
    refetchInterval: opts.refetchInterval,
    queryFn: async () => {
      const { data } = await apiClient.get<T>(url as string, { params: { organization_id: activeOrgId } });
      return data;
    },
  });
}

function useOrgMutation<TVars, TOut = unknown>(
  fn: (vars: TVars, orgId: string | null) => Promise<TOut>,
  invalidate: unknown[][],
  success?: string | ((out: TOut) => string | null)
) {
  const { activeOrgId } = useAuth();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (vars: TVars) => fn(vars, activeOrgId),
    onSuccess: (out) => {
      invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k }));
      const msg = typeof success === "function" ? success(out) : success;
      if (msg) toast.success(msg);
    },
    onError: (err) => toast.error(extractApiErrorMessage(err)),
  });
}

const p = (orgId: string | null) => ({ params: { organization_id: orgId } });

// ── Messaging settings, media, fields, tags ──────────────────────────────────

export const useMessagingSettings = () => useOrgQuery<MessagingSettings>(["messaging", "settings"], "/messaging/settings");

export const useUpdateMessagingSettings = () =>
  useOrgMutation<Partial<MessagingSettings>>(
    async (body, org) => (await apiClient.put("/messaging/settings", body, p(org))).data,
    [["messaging", "settings"]],
    "Messaging settings saved."
  );

export const useMediaAssets = () => useOrgQuery<MediaAsset[]>(["messaging", "media"], "/messaging/media");

export const useUploadMedia = () =>
  useOrgMutation<File, MediaAsset>(
    async (file, org) => {
      const fd = new FormData();
      fd.append("file", file);
      return (await apiClient.post("/messaging/media", fd, p(org))).data;
    },
    [["messaging", "media"]],
    "File uploaded."
  );

export const useCustomFields = () => useOrgQuery<CustomField[]>(["messaging", "custom-fields"], "/messaging/custom-fields");

export const useTags = () => useOrgQuery<Tag[]>(["tags"], "/tags");

export const useSetLeadOptOut = () =>
  useOrgMutation<{ leadId: string; opted_out: boolean }>(
    async ({ leadId, opted_out }) => (await apiClient.put(`/messaging/leads/${leadId}/opt-out`, { opted_out })).data,
    [["leads"]],
    "Marketing preference updated."
  );

// ── Lead import ──────────────────────────────────────────────────────────────

export const useLeadImports = () => useOrgQuery<LeadImport[]>(["imports"], "/leads/imports");

export function useLeadImport(id: string | null) {
  return useQuery({
    queryKey: ["imports", id],
    enabled: Boolean(id),
    queryFn: async () => (await apiClient.get<LeadImport>(`/leads/imports/${id}`)).data,
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      return s === "PARSING" || s === "IMPORTING" ? 1500 : false;
    },
  });
}

export function useImportRows(id: string | null, status: string | null) {
  return useQuery({
    queryKey: ["imports", id, "rows", status],
    enabled: Boolean(id),
    queryFn: async () =>
      (await apiClient.get<{ total: number; items: ImportRow[] }>(`/leads/imports/${id}/rows`, {
        params: { status: status && status !== "ALL" ? status : undefined, limit: 100 },
      })).data,
  });
}

export const useStartImport = () =>
  useOrgMutation<{ kind: "file"; file: File } | { kind: "url"; url: string } | { kind: "text"; text: string }, LeadImport>(
    async (v, org) => {
      if (v.kind === "file") {
        const fd = new FormData();
        fd.append("file", v.file);
        return (await apiClient.post("/leads/imports/file", fd, p(org))).data;
      }
      if (v.kind === "url") return (await apiClient.post("/leads/imports/url", { url: v.url }, p(org))).data;
      return (await apiClient.post("/leads/imports/text", { text: v.text }, p(org))).data;
    },
    [["imports"]]
  );

export const useSaveImportMapping = () =>
  useOrgMutation<{ id: string; columns: MappingColumn[]; default_country_code: string }, LeadImport>(
    async ({ id, ...body }) => (await apiClient.put(`/leads/imports/${id}/mapping`, body)).data,
    [["imports"]]
  );

export const useRunImport = () =>
  useOrgMutation<{ id: string; name: string; consent_confirmed: boolean; tags: string[]; duplicate_policy: string }, LeadImport>(
    async ({ id, ...body }) => (await apiClient.post(`/leads/imports/${id}/run`, body)).data,
    [["imports"], ["leads"]],
    "Import started."
  );

// ── Broadcasts ───────────────────────────────────────────────────────────────

export const useBroadcasts = () =>
  useOrgQuery<Broadcast[]>(["broadcasts"], "/broadcasts", { refetchInterval: 10000 });

export function useBroadcast(id: string | null) {
  return useQuery({
    queryKey: ["broadcasts", id],
    enabled: Boolean(id),
    queryFn: async () => (await apiClient.get<Broadcast>(`/broadcasts/${id}`)).data,
    refetchInterval: (q) => (["SENDING", "SCHEDULED"].includes(q.state.data?.status ?? "") ? 4000 : false),
  });
}

export function useBroadcastRecipients(id: string | null, status: string | null) {
  return useQuery({
    queryKey: ["broadcasts", id, "recipients", status],
    enabled: Boolean(id),
    queryFn: async () =>
      (await apiClient.get<{ total: number; counts: Record<string, number>; items: BroadcastRecipient[] }>(
        `/broadcasts/${id}/recipients`,
        { params: { status: status || undefined, limit: 100 } }
      )).data,
  });
}

export function useAudiencePreview(filter: AudienceFilter, enabled = true) {
  const { activeOrgId } = useAuth();
  return useQuery({
    queryKey: ["broadcasts", "audience", activeOrgId, JSON.stringify(filter)],
    enabled: Boolean(activeOrgId) && enabled,
    queryFn: async () =>
      (await apiClient.post<AudienceSummary>("/broadcasts/audience/preview", { audience_filter: filter }, p(activeOrgId))).data,
  });
}

export function useBroadcastPreview(id: string | null, version: string) {
  return useQuery({
    queryKey: ["broadcasts", id, "preview", version],
    enabled: Boolean(id),
    queryFn: async () =>
      (await apiClient.get<{ previews: Array<{ lead_name: string | null; text: string; missing: string[] }>; missing_count: number }>(
        `/broadcasts/${id}/preview`
      )).data,
  });
}

export type BroadcastInput = Partial<{
  name: string;
  audience_filter: AudienceFilter;
  template_name: string;
  template_language: string;
  variable_mapping: VariableMapping;
  header_media: { asset_id?: string } | Record<string, never>;
  reply_handling: "AI" | "HUMAN";
  ignore_quiet_hours: boolean;
}>;

export const useCreateBroadcast = () =>
  useOrgMutation<BroadcastInput, Broadcast>(
    async (body, org) => (await apiClient.post("/broadcasts", body, p(org))).data,
    [["broadcasts"]]
  );

/**
 * Create a draft when the user clicks, then open it. Drafts are never created by
 * just visiting a route: with cacheComponents, routes are kept alive as hidden
 * <Activity>, so "create on mount" effects don't re-run reliably.
 */
export function useStartBroadcast() {
  const router = useRouter();
  const create = useCreateBroadcast();
  const start = (importId?: string, listName?: string | null) =>
    create.mutate(
      {
        name: listName ? `Broadcast to ${listName}`.slice(0, 255) : "New broadcast",
        audience_filter: importId ? { import_ids: [importId] } : {},
      },
      { onSuccess: (b) => router.push(`/dashboard/broadcasts/view?id=${b.id}`) }
    );
  return { start, isPending: create.isPending };
}

export const useUpdateBroadcast = () =>
  useOrgMutation<{ id: string } & BroadcastInput, Broadcast>(
    async ({ id, ...body }) => (await apiClient.patch(`/broadcasts/${id}`, body)).data,
    [["broadcasts"]]
  );

export const useBroadcastAction = () =>
  useOrgMutation<{ id: string; action: "pause" | "resume" | "cancel" | "duplicate" | "delete" }, Broadcast | null>(
    async ({ id, action }) =>
      action === "delete"
        ? (await apiClient.delete(`/broadcasts/${id}`), null)
        : (await apiClient.post(`/broadcasts/${id}/${action}`)).data,
    [["broadcasts"]],
    () => "Done."
  );

export const useLaunchBroadcast = () =>
  useOrgMutation<{ id: string; confirm_count: number; scheduled_at?: string | null }, Broadcast>(
    async ({ id, ...body }) => (await apiClient.post(`/broadcasts/${id}/launch`, body)).data,
    [["broadcasts"]],
    (b) => (b.scheduled_at && new Date(b.scheduled_at) > new Date() ? "Campaign scheduled." : "Campaign is sending.")
  );

export const useTestBroadcast = () =>
  useOrgMutation<{ id: string; phones: string[] }, { results: Array<{ phone: string; ok: boolean; error?: string }> }>(
    async ({ id, phones }) => (await apiClient.post(`/broadcasts/${id}/test`, { phones })).data,
    [],
    (r) => (r.results.every((x) => x.ok) ? "Test message sent." : null)
  );

export interface AssistantResult {
  name: string;
  template: { name: string; language: string } | null;
  variable_mapping: VariableMapping;
  audience_filter: AudienceFilter;
  send_time_suggestion: string | null;
  template_draft: string | null;
  explanation: string;
  audience: AudienceSummary;
}

export const useBroadcastAssistant = () =>
  useOrgMutation<{ goal: string }, AssistantResult>(
    async (body, org) => (await apiClient.post("/broadcasts/assistant", body, p(org))).data,
    []
  );

// ── Automations ──────────────────────────────────────────────────────────────

export const useAutomations = () => useOrgQuery<AutomationSequence[]>(["automations"], "/automations");

export type SequenceInput = Omit<
  AutomationSequence,
  "id" | "is_active" | "enrolled_count" | "completed_count" | "cancelled_count" | "replied_count" | "created_at"
>;

export const useSaveAutomation = () =>
  useOrgMutation<{ id?: string; body: SequenceInput }, AutomationSequence>(
    async ({ id, body }, org) =>
      id
        ? (await apiClient.put(`/automations/${id}`, body)).data
        : (await apiClient.post("/automations", body, p(org))).data,
    [["automations"]],
    "Sequence saved."
  );

export const useToggleAutomation = () =>
  useOrgMutation<{ id: string; is_active: boolean }, AutomationSequence>(
    async ({ id, is_active }) => (await apiClient.put(`/automations/${id}/active`, { is_active })).data,
    [["automations"]],
    (s) => (s.is_active ? "Sequence is on." : "Sequence paused. Pending messages were cancelled.")
  );

export const useDeleteAutomation = () =>
  useOrgMutation<string>(async (id) => (await apiClient.delete(`/automations/${id}`)).data, [["automations"]], "Sequence deleted.");

export function useEnrollments(id: string | null) {
  return useQuery({
    queryKey: ["automations", id, "enrollments"],
    enabled: Boolean(id),
    queryFn: async () =>
      (await apiClient.get<{ items: Array<{ id: string; lead_name: string | null; phone: string; status: string; current_position: number; next_run_at: string | null; cancel_reason: string | null; last_error: string | null; created_at: string }> }>(
        `/automations/${id}/enrollments`
      )).data.items,
  });
}

export const useEnrollLeads = () =>
  useOrgMutation<{ id: string; lead_ids: string[] }, { enrolled: number; skipped: number }>(
    async ({ id, lead_ids }) => (await apiClient.post(`/automations/${id}/enroll`, { lead_ids })).data,
    [["automations"]],
    (r) => `Added ${r.enrolled} lead${r.enrolled === 1 ? "" : "s"}${r.skipped ? ` (${r.skipped} skipped)` : ""}.`
  );
