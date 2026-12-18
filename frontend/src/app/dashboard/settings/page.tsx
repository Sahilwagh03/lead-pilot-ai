"use client";

import { Suspense, useEffect, useState } from "react";
import {
  Bell,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  KeyRound,
  Loader2,
  RefreshCw,
  Save,
  Send,
  Trash2,
  Unlink,
  Video,
} from "lucide-react";
import { toast } from "sonner";
import { WEBHOOK_URLS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import { InstagramConnectorCard } from "@/components/integrations/instagram-connector-card";
import { MessagingSettingsCard } from "@/components/messaging/messaging-settings-card";
import { ApiKeysCard } from "@/components/settings/api-keys-card";
import { NotificationsCard } from "@/components/settings/notifications-card";
import {
  useConnectGoogleMeet,
  useDisconnectGoogleMeet,
  useGoogleMeetStatus,
} from "@/hooks/use-meetings";
import {
  useConnectMetaChannel,
  useConnectMetaOAuth,
  useDisconnectMetaChannel,
  useDiscoverMetaNumbers,
  useMetaStatus,
  useSendMetaTestMessage,
  type MetaDiscoveredNumber,
} from "@/hooks/use-meta";
import {
  useDeleteOrganization,
  useOrganizationMembers,
  useUpdateOrganization,
} from "@/hooks/use-organizations";
import { usePlaybook } from "@/hooks/use-playbook";
import { useChangePassword } from "@/hooks/use-rbac";
import { evaluatePasswordStrength } from "@/utils/password";
import { PasswordChecklist } from "@/components/auth/password-checklist";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent } from "@/components/ui/tabs";
import { ResponsiveTabsList, type ResponsiveTabItem } from "@/components/ui/responsive-tabs";
import { useUrlTab } from "@/hooks/use-url-tab";

const SETTINGS_TAB_VALUES = [
  "general",
  "integrations",
  "messaging",
  "api-keys",
  "notifications",
  "security",
] as const;

const SETTINGS_TABS: ResponsiveTabItem[] = [
  { value: "general", label: "General", icon: <Building2 className="h-4 w-4" /> },
  { value: "integrations", label: "Integrations", icon: <Video className="h-4 w-4" /> },
  { value: "messaging", label: "Messaging", icon: <Send className="h-4 w-4" /> },
  { value: "api-keys", label: "API Keys", icon: <KeyRound className="h-4 w-4" /> },
  { value: "notifications", label: "Notifications", icon: <Bell className="h-4 w-4" /> },
  { value: "security", label: "Security & Password", icon: <KeyRound className="h-4 w-4" /> },
];

export default function SettingsPage() {
  return (
    <Suspense>
      <SettingsContent />
    </Suspense>
  );
}

function SettingsContent() {
  const { user, activeOrgId, activeOrganization, isLoading: authLoading } = useAuth();
  const { data: members, isLoading: loadingMembers } = useOrganizationMembers(activeOrgId);
  const { data: playbook, isLoading: loadingPlaybook } = usePlaybook();
  const updateOrg = useUpdateOrganization(activeOrgId);
  const deleteOrg = useDeleteOrganization();
  const changePassword = useChangePassword();
  const { data: googleStatus, isLoading: loadingGoogle } = useGoogleMeetStatus();
  const connectGoogle = useConnectGoogleMeet();
  const disconnectGoogle = useDisconnectGoogleMeet();

  const { data: metaStatus, isLoading: loadingMeta } = useMetaStatus();
  const connectMetaOAuth = useConnectMetaOAuth();
  const discoverMetaNumbers = useDiscoverMetaNumbers();
  const connectMetaChannel = useConnectMetaChannel();
  const disconnectMeta = useDisconnectMetaChannel();
  const sendMetaTest = useSendMetaTestMessage();

  const [activeTab, setActiveTab] = useUrlTab(SETTINGS_TAB_VALUES, "general");

  // Meta WhatsApp Configuration State
  const [showMetaForm, setShowMetaForm] = useState(false);
  const [metaAccessToken, setMetaAccessToken] = useState("");
  const [metaWabaId, setMetaWabaId] = useState("1867694584400524");
  const [metaPhoneNumberId, setMetaPhoneNumberId] = useState("1372016022671262");
  const [metaVerifyToken, setMetaVerifyToken] = useState("");
  const [metaAppSecret, setMetaAppSecret] = useState("");
  const [discoveredNumbers, setDiscoveredNumbers] = useState<MetaDiscoveredNumber[]>([]);
  const [testToPhone, setTestToPhone] = useState("");

  // Organization Profile State
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("");
  const [website, setWebsite] = useState("");
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [language, setLanguage] = useState("en");

  // Password Change State
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  // Delete Organization Dialog
  const [openDeleteOrg, setOpenDeleteOrg] = useState(false);
  const [confirmOrgName, setConfirmOrgName] = useState("");

  useEffect(() => {
    if (!activeOrganization) return;
    const cp =
      playbook?.draft_version?.company_profile ??
      playbook?.active_version?.company_profile;
    setName(activeOrganization.name || cp?.business_name || "");
    setIndustry(activeOrganization.industry || cp?.industry || "");
    setWebsite(activeOrganization.website || cp?.website || "");
    setTimezone(activeOrganization.timezone ?? "Asia/Kolkata");
    setLanguage(activeOrganization.default_language ?? "en");
  }, [activeOrganization, playbook]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const googleParam = params.get("google");
    if (googleParam === "connected") {
      toast.success("Google Calendar & Google Meet connected!");
    } else if (googleParam === "error") {
      toast.error("Failed to connect Google Calendar. Please try again.");
    }
    const metaParam = params.get("meta");
    if (metaParam === "connected") {
      toast.success("Meta WhatsApp Business account connected!");
    } else if (metaParam === "error") {
      toast.error("Failed to connect Meta WhatsApp account. Please try again.");
    }
  }, []);

  const currentMember = members?.find((m) => m.user_id === user?.id);
  const isSuperAdmin = user?.role === "ADMIN";
  const canEditOrg =
    isSuperAdmin ||
    currentMember?.role === "OWNER" ||
    currentMember?.role === "ADMIN";
  const canDeleteOrg =
    Boolean(activeOrgId) &&
    activeOrgId !== "00000000-0000-0000-0000-000000000001" &&
    (isSuperAdmin || currentMember?.role === "OWNER");

  const { isValid: isPwdValid } = evaluatePasswordStrength(newPassword);

  const handleSaveOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    await updateOrg.mutateAsync({
      name: name.trim(),
      industry: industry.trim() || undefined,
      website: website.trim() || undefined,
      timezone: timezone.trim() || "Asia/Kolkata",
      default_language: language.trim() || "en",
    });
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isPwdValid) {
      toast.error("Please meet all password complexity requirements.");
      return;
    }
    if (newPassword !== confirmPassword) {
      toast.error("New password and confirmation do not match.");
      return;
    }
    await changePassword.mutateAsync({
      current_password: currentPassword,
      new_password: newPassword,
    });
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
  };

  if (authLoading || !activeOrganization || loadingMembers || loadingPlaybook) {
    return (
      <div className="space-y-6">
        <div className="space-y-2">
          <Skeleton className="h-8 w-36" />
          <Skeleton className="h-4 w-80" />
        </div>
        <Skeleton className="h-9 w-64" />
        <Card>
          <CardHeader className="space-y-2">
            <Skeleton className="h-5 w-40" />
            <Skeleton className="h-4 w-96" />
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Skeleton className="h-4 w-28" />
                <Skeleton className="h-9 w-full" />
              </div>
              <div className="space-y-2">
                <Skeleton className="h-4 w-20" />
                <Skeleton className="h-9 w-full" />
              </div>
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-2">
                <Skeleton className="h-4 w-16" />
                <Skeleton className="h-9 w-full" />
              </div>
              <div className="space-y-2">
                <Skeleton className="h-4 w-20" />
                <Skeleton className="h-9 w-full" />
              </div>
              <div className="space-y-2">
                <Skeleton className="h-4 w-28" />
                <Skeleton className="h-9 w-full" />
              </div>
            </div>
          </CardContent>
          <CardFooter className="justify-end border-t pt-4">
            <Skeleton className="h-9 w-32" />
          </CardFooter>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Settings</h1>
        <p className="text-sm text-muted-foreground">
          Manage your workspace configuration, account security, and lifecycle.
        </p>
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-6">
        <ResponsiveTabsList
          items={SETTINGS_TABS}
          value={activeTab}
          onValueChange={setActiveTab}
          ariaLabel="Settings sections"
        />

        <TabsContent value="messaging" className="space-y-6">
          <MessagingSettingsCard />
        </TabsContent>

        <TabsContent value="api-keys" className="space-y-6">
          <ApiKeysCard />
        </TabsContent>

        <TabsContent value="notifications" className="space-y-6">
          <NotificationsCard />
        </TabsContent>

        {/* General & Danger Zone */}
        <TabsContent value="general" className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Organization Profile</CardTitle>
              <CardDescription>
                Centralized profile for{" "}
                <span className="font-medium text-foreground">
                  {activeOrganization?.name ?? "your workspace"}
                </span>{" "}
                — name, industry, and website stay synced with your Business
                Playbook Identity.
              </CardDescription>
            </CardHeader>
            <form onSubmit={handleSaveOrg} className="space-y-4">
              <CardContent className="space-y-4 pt-2">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label>Organization Name</Label>
                    <Input
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      disabled={!canEditOrg}
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>Industry</Label>
                    <Input
                      value={industry}
                      onChange={(e) => setIndustry(e.target.value)}
                      disabled={!canEditOrg}
                      placeholder="e.g. Healthcare, Real Estate"
                    />
                  </div>
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <div className="space-y-1.5">
                    <Label>Website</Label>
                    <Input
                      value={website}
                      onChange={(e) => setWebsite(e.target.value)}
                      disabled={!canEditOrg}
                      placeholder="https://example.com"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>Timezone</Label>
                    <Input
                      value={timezone}
                      onChange={(e) => setTimezone(e.target.value)}
                      disabled={!canEditOrg}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>Default Language</Label>
                    <Input
                      value={language}
                      onChange={(e) => setLanguage(e.target.value)}
                      disabled={!canEditOrg}
                    />
                  </div>
                </div>
              </CardContent>
              {canEditOrg && (
                <CardFooter className="border-t pt-4 justify-end">
                  <Button type="submit" disabled={updateOrg.isPending}>
                    {updateOrg.isPending ? (
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    ) : (
                      <Save className="mr-2 h-4 w-4" />
                    )}
                    Save Changes
                  </Button>
                </CardFooter>
              )}
            </form>
          </Card>

          {/* Danger Zone */}
          {canDeleteOrg && activeOrganization && (
            <Card className="border-destructive/40">
              <CardHeader>
                <CardTitle className="text-base text-destructive">
                  Delete Organization
                </CardTitle>
                <CardDescription>
                  Permanently remove{" "}
                  <span className="font-semibold text-foreground">
                    {activeOrganization.name}
                  </span>{" "}
                  and all of its contents (leads, conversations, playbooks,
                  channels, roles, and organization-only user accounts). This
                  action is not reversible.
                </CardDescription>
              </CardHeader>
              <CardFooter className="border-t border-destructive/20 pt-4 justify-end">
                <Button
                  variant="destructive"
                  onClick={() => {
                    setConfirmOrgName("");
                    setOpenDeleteOrg(true);
                  }}
                >
                  <Trash2 className="mr-2 h-4 w-4" />
                  Delete Organization
                </Button>
              </CardFooter>
            </Card>
          )}
        </TabsContent>

        {/* Security & Password */}
        <TabsContent value="security" className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">Account Information</CardTitle>
                  <CardDescription>
                    Signed in as {user?.email}
                  </CardDescription>
                </div>
                <Badge variant="outline">
                  {isSuperAdmin
                    ? "SuperAdmin"
                    : currentMember?.custom_role_name ??
                      currentMember?.role ??
                      user?.role}
                </Badge>
              </div>
            </CardHeader>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Change Password</CardTitle>
              <CardDescription>
                Update your password to keep your account secure.
              </CardDescription>
            </CardHeader>
            <form onSubmit={handleChangePassword} className="space-y-4">
              <CardContent className="grid gap-6 md:grid-cols-2 items-start">
                <div className="space-y-4">
                  <div className="space-y-1.5">
                    <Label>Current / Initial Password</Label>
                    <Input
                      type="password"
                      value={currentPassword}
                      onChange={(e) => setCurrentPassword(e.target.value)}
                      placeholder="Enter current password"
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>New Password</Label>
                    <Input
                      type="password"
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      placeholder="Create a strong password"
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>Confirm New Password</Label>
                    <Input
                      type="password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Re-enter new password"
                      required
                    />
                  </div>
                </div>
                <div className="md:pt-5">
                  <PasswordChecklist password={newPassword} />
                </div>
              </CardContent>
              <CardFooter className="border-t pt-4 justify-end">
                <Button
                  type="submit"
                  disabled={changePassword.isPending || !isPwdValid}
                >
                  {changePassword.isPending && (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  )}
                  Update Password
                </Button>
              </CardFooter>
            </form>
          </Card>
        </TabsContent>

        {/* Integrations (Google Meet & Calendar) */}
        <TabsContent value="integrations" className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base flex items-center gap-2">
                    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                      <path
                        fill="#4285F4"
                        d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
                      />
                      <path
                        fill="#34A853"
                        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
                      />
                      <path
                        fill="#FBBC05"
                        d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
                      />
                      <path
                        fill="#EA4335"
                        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
                      />
                    </svg>
                    Google Calendar &amp; Google Meet
                  </CardTitle>
                  <CardDescription>
                    Connect your Google account to automatically generate Google
                    Meet links from Leads Pipeline, Live Inbox, and AI WhatsApp
                    conversations.
                  </CardDescription>
                </div>
                {googleStatus?.connected ? (
                  <Badge className="bg-emerald-600/15 text-emerald-500 border-emerald-500/30 w-fit">
                    <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                    Connected
                  </Badge>
                ) : (
                  <Badge variant="outline" className="w-fit">
                    Not Connected
                  </Badge>
                )}
              </div>
            </CardHeader>
            <CardContent className="space-y-4 pt-2">
              {loadingGoogle ? (
                <Skeleton className="h-16 w-full" />
              ) : googleStatus?.connected ? (
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-lg border p-4">
                  <div className="space-y-0.5">
                    <p className="text-sm font-medium">
                      Connected Account: {googleStatus.google_email}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Calendar: {googleStatus.calendar_id} • AI auto-booking is
                      enabled when leads confirm a meeting date &amp; time.
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="text-destructive hover:text-destructive"
                    disabled={disconnectGoogle.isPending}
                    onClick={() => void disconnectGoogle.mutateAsync()}
                  >
                    {disconnectGoogle.isPending ? (
                      <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Unlink className="mr-1.5 h-3.5 w-3.5" />
                    )}
                    Disconnect
                  </Button>
                </div>
              ) : (
                <div className="space-y-3 rounded-lg border bg-muted/30 p-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="space-y-1">
                      <p className="text-sm font-medium">
                        Sign in with Google to connect Calendar &amp; Meet
                      </p>
                      <p className="text-xs text-muted-foreground">
                        Grant one-click permission for this workspace to create
                        Google Calendar events and share{" "}
                        <span className="font-mono">meet.google.com</span>{" "}
                        links automatically.
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      className="text-zinc-900 dark:text-white shrink-0"
                      disabled={connectGoogle.isPending}
                      onClick={() => void connectGoogle.mutateAsync()}
                    >
                      {connectGoogle.isPending ? (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      ) : (
                        <svg className="mr-2 h-4 w-4" viewBox="0 0 24 24">
                          <path
                            fill="#4285F4"
                            d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
                          />
                          <path
                            fill="#34A853"
                            d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
                          />
                          <path
                            fill="#FBBC05"
                            d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
                          />
                          <path
                            fill="#EA4335"
                            d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
                          />
                        </svg>
                      )}
                      Continue with Google
                    </Button>
                  </div>
                  {isSuperAdmin && !googleStatus?.oauth_configured && (
                    <p className="text-[11px] text-muted-foreground pt-1 border-t">
                      Platform Admin note: configure{" "}
                      <span className="font-mono">GOOGLE_CLIENT_ID</span> &amp;{" "}
                      <span className="font-mono">GOOGLE_CLIENT_SECRET</span>{" "}
                      once on the server (redirect URI:{" "}
                      <span className="font-mono">
                        {googleStatus?.redirect_uri ||
                          "http://localhost:8000/api/v1/integrations/google/callback"}
                      </span>
                      ) so all tenant workspaces can sign in with Google.
                    </p>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Meta WhatsApp Business Integration */}
          <Card>
            <CardHeader>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base flex items-center gap-2">
                    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                      <path
                        fill="#0081FB"
                        d="M6.897 4C4.07 4 2 6.868 2 10.453c0 3.404 1.662 6.547 4.46 6.547 1.644 0 2.948-.98 4.472-3.48l1.07-1.766 1.07 1.766c1.524 2.5 2.828 3.48 4.472 3.48C20.338 17 22 13.857 22 10.453 22 6.868 19.93 4 17.103 4c-1.883 0-3.362 1.168-5.103 3.845C10.259 5.168 8.78 4 6.897 4Zm0 2.13c1.216 0 2.27.96 3.746 3.29l.17.272-.17.272C9.248 12.164 8.07 14.87 6.46 14.87c-1.45 0-2.33-2.063-2.33-4.417 0-2.444.97-4.323 2.767-4.323Zm10.206 0c1.797 0 2.767 1.879 2.767 4.323 0 2.354-.88 4.417-2.33 4.417-1.61 0-2.788-2.706-4.183-4.906l-.17-.272.17-.272c1.476-2.33 2.53-3.29 3.746-3.29Z"
                      />
                    </svg>
                    Meta WhatsApp Business
                  </CardTitle>
                  <CardDescription>
                    Connect your Meta account to link your WhatsApp Business
                    number for AI conversations, Live Inbox, and automatic
                    webhook setup.
                  </CardDescription>
                </div>
                {metaStatus?.connected ? (
                  <Badge className="bg-emerald-600/15 text-emerald-500 border-emerald-500/30 w-fit">
                    <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                    Connected
                  </Badge>
                ) : (
                  <Badge variant="outline" className="w-fit">
                    Not Connected
                  </Badge>
                )}
              </div>
            </CardHeader>
            <CardContent className="space-y-4 pt-2">
              {loadingMeta ? (
                <Skeleton className="h-16 w-full" />
              ) : metaStatus?.connected ? (
                <div className="space-y-3">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-lg border p-4">
                    <div className="space-y-1">
                      <p className="text-sm font-medium">
                        Connected Number:{" "}
                        {metaStatus.display_phone_number ||
                          metaStatus.phone_number_id}
                        {metaStatus.verified_name
                          ? ` (${metaStatus.verified_name})`
                          : ""}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        Phone ID: <span className="font-mono">{metaStatus.phone_number_id}</span>
                        {metaStatus.waba_id ? (
                          <>
                            {" "}• WABA: <span className="font-mono">{metaStatus.waba_id}</span>
                          </>
                        ) : null}
                        {metaStatus.quality_rating ? ` • Quality: ${metaStatus.quality_rating}` : ""}
                      </p>
                      {metaStatus.channels.length > 1 && (
                        <div className="flex items-center gap-2 pt-1">
                          <Label className="text-xs text-muted-foreground">
                            Active Number:
                          </Label>
                          <select
                            className="h-7 rounded-md border bg-background px-2 text-xs"
                            value={metaStatus.phone_number_id || ""}
                            disabled={connectMetaChannel.isPending}
                            onChange={(e) => {
                              const picked = metaStatus.channels.find(
                                (c) => c.phone_number_id === e.target.value
                              );
                              if (picked) {
                                void connectMetaChannel.mutateAsync({
                                  phone_number_id: picked.phone_number_id,
                                  waba_id: picked.waba_id || undefined,
                                  display_phone_number:
                                    picked.display_phone_number || undefined,
                                  subscribe_webhook: true,
                                });
                              }
                            }}
                          >
                            {metaStatus.channels.map((c) => (
                              <option key={c.phone_number_id} value={c.phone_number_id}>
                                {c.display_phone_number || c.phone_number_id}
                                {c.verified_name ? ` — ${c.verified_name}` : ""}
                              </option>
                            ))}
                          </select>
                        </div>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="text-destructive hover:text-destructive"
                        disabled={disconnectMeta.isPending}
                        onClick={() => void disconnectMeta.mutateAsync()}
                      >
                        {disconnectMeta.isPending ? (
                          <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Unlink className="mr-1.5 h-3.5 w-3.5" />
                        )}
                        Disconnect
                      </Button>
                    </div>
                  </div>

                  <div className="relative flex items-center py-1">
                    <div className="flex-grow border-t border-border" />
                    <button
                      type="button"
                      onClick={() => setShowMetaForm((v) => !v)}
                      className="mx-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
                    >
                      <span>or</span>
                      <span className="font-medium">
                        {showMetaForm
                          ? "Hide manual setup"
                          : "Webhook & manual setup"}
                      </span>
                      {showMetaForm ? (
                        <ChevronUp className="h-3 w-3" />
                      ) : (
                        <ChevronDown className="h-3 w-3" />
                      )}
                    </button>
                    <div className="flex-grow border-t border-border" />
                  </div>
                </div>
              ) : (
                <div className="space-y-3 rounded-lg border bg-muted/30 p-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="space-y-1">
                      <p className="text-sm font-medium">
                        Sign in with Meta to connect WhatsApp Business
                      </p>
                      <p className="text-xs text-muted-foreground">
                        Grant one-click permission for this workspace to connect
                        your WhatsApp Business number and configure webhooks
                        automatically.
                      </p>
                    </div>
                    <Button
                      type="button"
                      className="bg-[#0081FB] hover:bg-[#0070DC] text-white shrink-0"
                      disabled={connectMetaOAuth.isPending}
                      onClick={() => void connectMetaOAuth.mutateAsync()}
                    >
                      {connectMetaOAuth.isPending ? (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      ) : (
                        <svg className="mr-2 h-4 w-4" viewBox="0 0 24 24" aria-hidden="true">
                          <path
                            fill="currentColor"
                            d="M6.897 4C4.07 4 2 6.868 2 10.453c0 3.404 1.662 6.547 4.46 6.547 1.644 0 2.948-.98 4.472-3.48l1.07-1.766 1.07 1.766c1.524 2.5 2.828 3.48 4.472 3.48C20.338 17 22 13.857 22 10.453 22 6.868 19.93 4 17.103 4c-1.883 0-3.362 1.168-5.103 3.845C10.259 5.168 8.78 4 6.897 4Zm0 2.13c1.216 0 2.27.96 3.746 3.29l.17.272-.17.272C9.248 12.164 8.07 14.87 6.46 14.87c-1.45 0-2.33-2.063-2.33-4.417 0-2.444.97-4.323 2.767-4.323Zm10.206 0c1.797 0 2.767 1.879 2.767 4.323 0 2.354-.88 4.417-2.33 4.417-1.61 0-2.788-2.706-4.183-4.906l-.17-.272.17-.272c1.476-2.33 2.53-3.29 3.746-3.29Z"
                          />
                        </svg>
                      )}
                      Continue with Meta
                    </Button>
                  </div>

                  {isSuperAdmin && !metaStatus?.oauth_enabled && (
                    <p className="text-[11px] text-muted-foreground pt-2 border-t">
                      Platform Admin note: configure{" "}
                      <span className="font-mono">META_APP_ID</span> &amp;{" "}
                      <span className="font-mono">META_APP_SECRET</span> once on
                      the server (redirect URI:{" "}
                      <span className="font-mono">
                        {metaStatus?.redirect_uri ||
                          "http://localhost:8000/api/v1/integrations/meta/callback"}
                      </span>
                      ) so all tenant workspaces can sign in with Meta.
                    </p>
                  )}
                </div>
              )}

              {(showMetaForm || !metaStatus?.connected) && !loadingMeta && (
                <>
                  {!metaStatus?.connected && (
                    <div className="relative flex items-center py-1">
                      <div className="flex-grow border-t border-border" />
                      <span className="mx-3 text-xs uppercase tracking-wider text-muted-foreground">
                        or
                      </span>
                      <div className="flex-grow border-t border-border" />
                    </div>
                  )}
                  <div className="space-y-4 rounded-lg border bg-muted/20 p-4">
                  {metaStatus?.connected && (
                    <>
                      <div className="grid gap-2 sm:grid-cols-2 text-xs">
                        <div className="flex items-center justify-between gap-2 rounded bg-muted/40 px-2.5 py-1.5">
                          <span className="text-muted-foreground truncate">
                            Webhook:{" "}
                            <span className="font-mono text-foreground">
                              /webhooks/whatsapp
                            </span>
                          </span>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="h-6 w-6 shrink-0"
                            onClick={() => {
                              void navigator.clipboard.writeText(WEBHOOK_URLS.WHATSAPP);
                              toast.success("Webhook URL copied");
                            }}
                          >
                            <Copy className="h-3 w-3" />
                          </Button>
                        </div>
                        <div className="flex items-center justify-between gap-2 rounded bg-muted/40 px-2.5 py-1.5">
                          <span className="text-muted-foreground truncate">
                            Verify Token:{" "}
                            <span className="font-mono text-foreground">
                              {metaStatus.verify_token}
                            </span>
                          </span>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="h-6 w-6 shrink-0"
                            onClick={() => {
                              void navigator.clipboard.writeText(
                                metaStatus.verify_token
                              );
                              toast.success("Verify token copied");
                            }}
                          >
                            <Copy className="h-3 w-3" />
                          </Button>
                        </div>
                      </div>

                      <div className="flex flex-col sm:flex-row gap-2">
                        <Input
                          value={testToPhone}
                          onChange={(e) => setTestToPhone(e.target.value)}
                          placeholder="Send test WhatsApp to (e.g. 919324235779)"
                          className="h-8 text-xs"
                        />
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          className="h-8 shrink-0"
                          disabled={sendMetaTest.isPending || !testToPhone.trim()}
                          onClick={() =>
                            void sendMetaTest.mutateAsync({
                              to_phone: testToPhone.trim(),
                            })
                          }
                        >
                          {sendMetaTest.isPending ? (
                            <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Send className="mr-1.5 h-3.5 w-3.5" />
                          )}
                          Send Test
                        </Button>
                      </div>
                    </>
                  )}

                  <div
                    className={`space-y-3 ${
                      metaStatus?.connected ? "pt-2 border-t" : ""
                    }`}
                  >
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1.5 sm:col-span-2">
                        <Label className="text-xs">
                          Meta Access Token{" "}
                          {metaStatus?.has_access_token &&
                            "(leave blank to keep existing)"}
                        </Label>
                        <Input
                          type="password"
                          value={metaAccessToken}
                          onChange={(e) => setMetaAccessToken(e.target.value)}
                          placeholder="EAAG..."
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label className="text-xs">WABA ID (Optional)</Label>
                        <Input
                          value={metaWabaId}
                          onChange={(e) => setMetaWabaId(e.target.value)}
                          placeholder="WhatsApp Business Account ID"
                        />
                      </div>
                      <div className="flex items-end">
                        <Button
                          type="button"
                          variant="outline"
                          className="w-full"
                          disabled={
                            discoverMetaNumbers.isPending ||
                            (!metaAccessToken.trim() &&
                              !metaStatus?.has_access_token)
                          }
                          onClick={async () => {
                            const nums = await discoverMetaNumbers.mutateAsync({
                              access_token: metaAccessToken.trim() || undefined,
                              waba_id: metaWabaId.trim() || undefined,
                            });
                            setDiscoveredNumbers(nums);
                            if (nums.length > 0) {
                              setMetaPhoneNumberId(nums[0].phone_number_id);
                              setMetaWabaId(nums[0].waba_id);
                              toast.success(`Found ${nums.length} number(s).`);
                            } else {
                              toast.info("No phone numbers found.");
                            }
                          }}
                        >
                          {discoverMetaNumbers.isPending ? (
                            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                          ) : (
                            <RefreshCw className="mr-2 h-4 w-4" />
                          )}
                          Fetch Numbers
                        </Button>
                      </div>
                    </div>

                    {discoveredNumbers.length > 0 && (
                      <div className="grid gap-2 sm:grid-cols-2">
                        {discoveredNumbers.map((num) => (
                          <button
                            key={num.phone_number_id}
                            type="button"
                            onClick={() => {
                              setMetaPhoneNumberId(num.phone_number_id);
                              setMetaWabaId(num.waba_id);
                            }}
                            className={`text-left rounded-md border p-2 text-xs transition-colors ${
                              metaPhoneNumberId === num.phone_number_id
                                ? "border-primary bg-primary/10"
                                : "hover:bg-muted"
                            }`}
                          >
                            <div className="font-medium">
                              {num.display_phone_number || num.phone_number_id}
                            </div>
                            <div className="text-muted-foreground truncate">
                              {num.verified_name || "Unverified"} • {num.phone_number_id}
                            </div>
                          </button>
                        ))}
                      </div>
                    )}

                    <div className="grid gap-3 sm:grid-cols-3">
                      <div className="space-y-1.5">
                        <Label className="text-xs">Phone Number ID *</Label>
                        <Input
                          value={metaPhoneNumberId}
                          onChange={(e) => setMetaPhoneNumberId(e.target.value)}
                          placeholder="e.g. 987654321098765"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label className="text-xs">Verify Token</Label>
                        <Input
                          value={metaVerifyToken}
                          onChange={(e) => setMetaVerifyToken(e.target.value)}
                          placeholder={metaStatus?.verify_token || "Verify token"}
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label className="text-xs">App Secret (Optional)</Label>
                        <Input
                          type="password"
                          value={metaAppSecret}
                          onChange={(e) => setMetaAppSecret(e.target.value)}
                          placeholder="Meta App Secret"
                        />
                      </div>
                    </div>

                    <div className="flex justify-end">
                      <Button
                        type="button"
                        size="sm"
                        disabled={
                          connectMetaChannel.isPending || !metaPhoneNumberId.trim()
                        }
                        onClick={async () => {
                          await connectMetaChannel.mutateAsync({
                            access_token: metaAccessToken.trim() || undefined,
                            phone_number_id: metaPhoneNumberId.trim(),
                            waba_id: metaWabaId.trim() || undefined,
                            verify_token: metaVerifyToken.trim() || undefined,
                            app_secret: metaAppSecret.trim() || undefined,
                            subscribe_webhook: true,
                          });
                          setMetaAccessToken("");
                          setMetaAppSecret("");
                          setShowMetaForm(false);
                        }}
                      >
                        {connectMetaChannel.isPending ? (
                          <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Save className="mr-1.5 h-3.5 w-3.5" />
                        )}
                        Save &amp; Connect
                      </Button>
                    </div>
                  </div>
                </div>
                </>
              )}
            </CardContent>
          </Card>

          {/* Separate Instagram Business Login Integration */}
          <InstagramConnectorCard />
        </TabsContent>
      </Tabs>

      {/* Delete Organization Confirmation Dialog */}
      <Dialog open={openDeleteOrg} onOpenChange={setOpenDeleteOrg}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="text-destructive">
              Delete {activeOrganization?.name}?
            </DialogTitle>
            <DialogDescription>
              This action cannot be undone. All leads, messages, playbooks,
              roles, and users belonging exclusively to this organization will
              be permanently deleted.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <Label className="text-xs">
              Type{" "}
              <span className="font-mono font-semibold">
                {activeOrganization?.name}
              </span>{" "}
              to confirm:
            </Label>
            <Input
              value={confirmOrgName}
              onChange={(e) => setConfirmOrgName(e.target.value)}
              placeholder={activeOrganization?.name}
            />
          </div>
          <DialogFooter className="pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setOpenDeleteOrg(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={
                deleteOrg.isPending ||
                confirmOrgName !== activeOrganization?.name
              }
              onClick={async () => {
                if (!activeOrgId) return;
                await deleteOrg.mutateAsync(activeOrgId);
                setOpenDeleteOrg(false);
              }}
            >
              {deleteOrg.isPending && (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              )}
              Permanently Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
