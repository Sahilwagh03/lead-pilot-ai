export type UserRole = "ADMIN" | "MANAGER" | "AGENT";

export interface User {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  must_change_password?: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  name: string;
  email: string;
  password: string;
  business_name: string;
  industry?: string;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  industry?: string | null;
  description?: string | null;
  website?: string | null;
  timezone: string;
  default_language: string;
  status: string;
  owner_temporary_password?: string | null;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppChannel {
  id: string;
  organization_id: string;
  provider: "META_CLOUD";
  phone_number_id: string;
  waba_id?: string | null;
  display_phone_number?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export type OrganizationRole = "OWNER" | "ADMIN" | "MANAGER" | "AGENT";

export interface Permission {
  id: string;
  code: string;
  name: string;
  description?: string | null;
  category: string;
}

export interface Role {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description?: string | null;
  is_system: boolean;
  permissions: Permission[];
  created_at: string;
}

export interface RoleCreate {
  name: string;
  description?: string;
  permission_ids: string[];
}

export interface RoleUpdate {
  name?: string;
  description?: string;
  permission_ids?: string[];
}

export interface OrganizationMember {
  id: string;
  organization_id: string;
  user_id: string;
  name: string;
  email: string;
  role: OrganizationRole;
  custom_role_id?: string | null;
  custom_role_name?: string | null;
  is_active: boolean;
  must_change_password?: boolean;
  temporary_password?: string | null;
  created_at: string;
}

export interface OrganizationMemberCreate {
  name: string;
  email: string;
  password?: string;
  role: OrganizationRole;
  custom_role_id?: string;
}

export interface OrganizationMemberUpdate {
  role?: OrganizationRole;
  custom_role_id?: string;
  is_active?: boolean;
}

export interface CompanyProfile {
  business_name: string;
  industry?: string | null;
  description?: string | null;
  website?: string | null;
  operating_hours: string;
  locations: string[];
  target_customers?: string | null;
}

export interface ServicePricingItem {
  name: string;
  description?: string | null;
  starting_price?: number | null;
  currency: string;
  pricing_conditions?: string | null;
  included_features: string[];
  exclusions: string[];
  additional_notes?: string | null;
}

export interface PortfolioSampleItem {
  name: string;
  url: string;
  item_type?: string | null;
  notes?: string | null;
}

export interface PortfolioWorkItem {
  title: string;
  service_name?: string | null;
  drive_url: string;
  summary?: string | null;
  highlights: string[];
  items?: PortfolioSampleItem[];
}

export interface CommunicationConfig {
  assistant_name: string;
  tone: string;
  language_preferences: string[];
  response_length: string;
  greeting_style: string;
  communication_restrictions: string[];
}

export interface QualificationField {
  name: string;
  type: string;
  required: boolean;
  prompt?: string | null;
  options: string[];
}

export interface QualificationConfig {
  target_fields: QualificationField[];
  max_questions_per_message: number;
}

export interface BusinessPolicyItem {
  topic: string;
  policy: string;
}

export interface HandoffConfig {
  triggers: string[];
  handoff_message: string;
}

export interface PlaybookDraftUpdate {
  company_profile?: CompanyProfile;
  services_and_pricing?: ServicePricingItem[];
  portfolio_items?: PortfolioWorkItem[];
  communication_config?: CommunicationConfig;
  qualification_config?: QualificationConfig;
  business_policies?: BusinessPolicyItem[];
  handoff_config?: HandoffConfig;
  additional_knowledge?: string;
}

export interface PlaybookVersion {
  id: string;
  playbook_id: string;
  version_number: number;
  status: "DRAFT" | "PUBLISHED" | "ARCHIVED";
  company_profile: CompanyProfile;
  services_and_pricing: ServicePricingItem[];
  portfolio_items?: PortfolioWorkItem[];
  communication_config: CommunicationConfig;
  qualification_config: QualificationConfig;
  business_policies: BusinessPolicyItem[];
  handoff_config: HandoffConfig;
  additional_knowledge: string;
  content_hash?: string | null;
  created_at: string;
  published_at?: string | null;
}

export interface PlaybookResponse {
  id: string;
  organization_id: string;
  ai_agent_id: string;
  active_version_id?: string | null;
  active_version?: PlaybookVersion | null;
  draft_version?: PlaybookVersion | null;
}

export interface ValidationResultResponse {
  is_valid: boolean;
  errors: string[];
  warnings: string[];
}

export interface PlainLanguageExtractResponse {
  raw_input: string;
  suggested_draft: PlaybookDraftUpdate;
  confidence: number;
  notes: string[];
}

export interface KnowledgeSourceResponse {
  id: string;
  organization_id: string;
  source_type: string;
  title: string;
  source_url?: string | null;
  original_filename?: string | null;
  extraction_status: string;
  extracted_content: string;
  source_metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface TestChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface TestChatRequest {
  message: string;
  use_draft: boolean;
  history: TestChatTurn[];
}

export interface TestChatResponse {
  reply: string;
  detected_language: string;
  intent: string;
  interested_service?: string | null;
  budget_min?: number | null;
  budget_max?: number | null;
  timeline?: string | null;
  suggested_tags: string[];
  human_handoff_requested: boolean;
  confidence: number;
  playbook_version_used: number;
  system_instruction_preview: string;
}

export interface DashboardOverview {
  total_leads: number;
  new_leads: number;
  qualified_leads: number;
  hot_leads: number;
  converted_leads: number;
  follow_up_required: number;
  human_handoffs: number;
  conversion_rate: number;
  ai_messages_sent: number;
  estimated_ai_cost_usd: number;
}

export interface GroupCount {
  key: string;
  count: number;
  percentage: number;
}

/** Delivered WhatsApp messages. The four categories count only charged ones. */
export interface WhatsAppUsage {
  marketing: number;
  utility: number;
  authentication: number;
  service: number;
  /** First 1,000 service messages each month. */
  free_service_tier: number;
  /** Sent in a Click-to-WhatsApp free entry point window. */
  free_entry_point: number;
}

export interface AIUsageMetrics {
  total_ai_runs: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_estimated_cost_usd: number;
  average_latency_seconds: number;
  model: string;
  provider?: string;
}

export type LeadStatus =
  | "NEW"
  | "AI_ENGAGED"
  | "QUALIFYING"
  | "QUALIFIED"
  | "FOLLOW_UP_REQUIRED"
  | "HUMAN_HANDOFF"
  | "CONVERTED"
  | "LOST"
  | "SPAM";

export type LeadTemperature = "HOT" | "WARM" | "COLD" | "UNCLASSIFIED";

export interface Lead {
  id: string;
  name?: string | null;
  email?: string | null;
  whatsapp_phone?: string | null;
  whatsapp_contact_id?: string | null;
  instagram_user_id?: string | null;
  instagram_username?: string | null;
  source: string;
  current_status: LeadStatus;
  temperature: LeadTemperature;
  lead_score: number;
  assigned_agent_id?: string | null;
  first_contact_at: string;
  last_contact_at: string;
  last_customer_message_at?: string | null;
  last_agent_message_at?: string | null;
  marketing_opt_out_at?: string | null;
  marketing_opt_out_source?: string | null;
  consent_source?: string | null;
  consent_at?: string | null;
  custom_fields?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface LeadDetail extends Lead {
  qualification?: {
    id: string;
    service_interest?: string | null;
    budget_min?: number | null;
    budget_max?: number | null;
    timeline?: string | null;
    business_type?: string | null;
    city_or_location?: string | null;
    notes?: string | null;
    qualification_confidence?: number | null;
  } | null;
  tags: { id: string; name: string; category: string; color?: string | null }[];
}

export type ConversationMode = "AI_ACTIVE" | "HUMAN_ACTIVE" | "AI_PAUSED";

export interface Conversation {
  id: string;
  lead_id: string;
  channel: string;
  mode: ConversationMode;
  assigned_agent_id?: string | null;
  last_message_at?: string | null;
  last_customer_message_at?: string | null;
  customer_service_window_expires_at?: string | null;
  ai_paused_until?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  whatsapp_message_id?: string | null;
  direction: "INBOUND" | "OUTBOUND";
  sender_type: "CUSTOMER" | "AI" | "HUMAN_AGENT" | "SYSTEM";
  message_type: string;
  content?: string | null;
  delivery_status: string;
  sent_at?: string | null;
  received_at?: string | null;
  created_at: string;
}

export interface GoogleIntegrationStatus {
  oauth_configured: boolean;
  connected: boolean;
  needs_reconnect?: boolean;
  last_error?: string | null;
  google_email?: string | null;
  calendar_id: string;
  redirect_uri: string;
}

export interface LeadMeeting {
  id: string;
  organization_id: string;
  lead_id: string;
  title: string;
  description?: string | null;
  start_time: string;
  end_time: string;
  timezone: string;
  attendee_email?: string | null;
  google_event_id?: string | null;
  meet_link?: string | null;
  status: "SCHEDULED" | "COMPLETED" | "CANCELLED";
  booked_by: string;
  created_at: string;
}

export interface ScheduleMeetingRequest {
  lead_id: string;
  title: string;
  description?: string;
  start_time: string;
  duration_minutes: number;
  timezone: string;
  attendee_email?: string;
  send_whatsapp_notification: boolean;
}

export type KnowledgeCategory =
  | "BUSINESS_INFO"
  | "SERVICES"
  | "PRICING"
  | "FAQ"
  | "PROCESS"
  | "POLICIES"
  | "CONTACT"
  | "OTHER";

export interface KnowledgeEntry {
  id: string;
  category: KnowledgeCategory;
  title: string;
  question?: string | null;
  answer?: string | null;
  content: string;
  language: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeCreateRequest {
  category: KnowledgeCategory;
  title: string;
  question?: string | null;
  answer?: string | null;
  content: string;
  language?: string;
  is_active?: boolean;
}

export interface KnowledgeUpdateRequest {
  category?: KnowledgeCategory;
  title?: string;
  question?: string | null;
  answer?: string | null;
  content?: string;
  language?: string;
  is_active?: boolean;
}

export interface KnowledgeSource {
  id: string;
  organization_id: string;
  source_type: string;
  title: string;
  source_url?: string | null;
  original_filename?: string | null;
  extraction_status: string;
  extracted_content: string;
  source_metadata: Record<string, unknown>;
  content_checksum?: string | null;
  duplicate?: boolean;
  created_at: string;
  updated_at: string;
}

export interface CampaignAttribution {
  id: string;
  lead_id: string;
  conversation_id?: string | null;
  source_type: string;
  source_id?: string | null;
  source_url?: string | null;
  source_metadata?: Record<string, unknown> | null;
  ctwa_clid?: string | null;
  first_seen_at: string;
}

export interface InstagramAccountInfo {
  id: string;
  instagram_account_id: string;
  username?: string | null;
  name?: string | null;
  profile_picture_url?: string | null;
  auto_reply_requests: boolean;
  token_expires_at?: string | null;
  masked_token?: string | null;
  status: string;
}

// ── AI Copilot ───────────────────────────────────────────────────────────────

export interface CopilotOp {
  op: string;
  path: string;
  match?: Record<string, unknown> | null;
  value?: unknown;
  reason?: string | null;
}

export type CopilotTurnKind = "answer" | "clarify" | "proposal";

export interface CopilotTurn {
  kind: CopilotTurnKind;
  message: string;
  summary?: string | null;
  ops: CopilotOp[];
  warnings: string[];
}

export type ProposalStatus = "PENDING" | "APPLIED" | "DISCARDED" | "SUPERSEDED" | "CONFLICT";

export interface CopilotSession {
  id: string;
  organization_id: string;
  messages: Array<{ role: "user" | "assistant"; content: string }>;
  created_at: string;
  updated_at: string;
}

export interface CopilotMessageResponse {
  session_id: string;
  turn: CopilotTurn;
  proposal_id?: string | null;
  proposal_status?: ProposalStatus | null;
}

export interface CopilotProposal {
  id: string;
  organization_id: string;
  session_id: string;
  base_version_id: string;
  summary: string;
  ops: CopilotOp[];
  before_snapshot?: Record<string, unknown> | null;
  after_snapshot?: Record<string, unknown> | null;
  status: ProposalStatus;
  applied_version_id?: string | null;
  preview_results?: Record<string, unknown> | null;
  warnings?: string[] | null;
  created_at: string;
  decided_at?: string | null;
}

export interface CopilotPreviewResponse {
  proposal_id: string;
  sample_message: string;
  before_reply: string;
  after_reply: string;
  suggested_messages: string[];
}

export interface DraftStatusResponse {
  has_draft: boolean;
  change_source?: string | null;
  updated_at?: string | null;
}

export interface FieldDiff {
  path: string;
  before: unknown;
  after: unknown;
}

export interface VersionDiffResponse {
  version_id: string;
  against_version_id?: string | null;
  diffs: FieldDiff[];
}

// ── Instagram ─────────────────────────────────────────────────────────────────

export interface InstagramIntegrationStatus {
  connected: boolean;
  oauth_enabled: boolean;
  redirect_uri: string;
  verify_token: string;
  account?: InstagramAccountInfo | null;
}


// ── Notifications & Web Push ──────────────────────────────────────────────────

export type NotificationType =
  | "HUMAN_HANDOFF"
  | "INBOUND_MESSAGE"
  | "LEAD_CREATED"
  | "LEAD_QUALIFIED"
  | "LEAD_STATUS_CHANGED"
  | "MEETING_SCHEDULED"
  | "MEETING_CANCELLED"
  | "BROADCAST_COMPLETED"
  | "IMPORT_COMPLETED"
  | "INTEGRATION_ALERT"
  | "SYSTEM_ALERT";

export type NotificationPriority = "LOW" | "NORMAL" | "HIGH" | "URGENT";

export interface NotificationItem {
  id: string;
  organization_id: string;
  user_id: string;
  type: NotificationType | string;
  priority: NotificationPriority | string;
  title: string;
  body: string;
  entity_type?: string | null;
  entity_id?: string | null;
  action_url?: string | null;
  metadata: Record<string, unknown>;
  is_read: boolean;
  read_at?: string | null;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  next_cursor?: string | null;
  unread_count: number;
}

export interface UnreadCountResponse {
  unread_count: number;
}

export interface QuietHoursConfig {
  enabled: boolean;
  start: string;
  end: string;
  timezone: string;
}

export interface NotificationPreferences {
  organization_id: string;
  user_id: string;
  in_app_enabled: boolean;
  push_enabled: boolean;
  sound_enabled: boolean;
  muted_types: string[];
  quiet_hours: QuietHoursConfig;
  updated_at: string;
}

export interface NotificationPreferencesUpdate {
  in_app_enabled?: boolean;
  push_enabled?: boolean;
  sound_enabled?: boolean;
  muted_types?: string[];
  quiet_hours?: QuietHoursConfig;
}

export interface StreamTicketResponse {
  ticket: string;
  expires_in_seconds: number;
}
