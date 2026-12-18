"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BookOpen,
  Bot,
  Building2,
  Calendar,
  Check,
  ChevronsUpDown,
  Copy,
  Database,
  FileText,
  LayoutDashboard,
  Loader2,
  LogOut,
  Megaphone,
  MessageSquare,
  Moon,
  Plus,
  Settings,
  Shield,
  Sparkles,
  Sun,
  Send,
  Users,
  Workflow,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/context/auth-context";
import { LeadFlowLogo } from "@/components/brand/leadflow-logo";
import {
  useCreateOrganization,
  useOrganizationMembers,
} from "@/hooks/use-organizations";
import { ChangePasswordDialog } from "@/components/auth/change-password-dialog";
import { GoogleReconnectBanner } from "@/components/integrations/google-reconnect-banner";
import { NotificationBell } from "@/components/layout/notification-bell";
import { useNotificationStream } from "@/hooks/use-notifications";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { getAvatarColor } from "@/utils/formatters";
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
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Separator } from "@/components/ui/separator";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarTrigger,
} from "@/components/ui/sidebar";

const NAV_GROUPS = [
  {
    label: null,
    items: [{ href: "/dashboard", label: "Overview", icon: LayoutDashboard }],
  },
  {
    label: "Sales",
    items: [
      { href: "/dashboard/inbox", label: "Live Inbox", icon: MessageSquare },
      { href: "/dashboard/leads", label: "Leads Pipeline", icon: Users },
      { href: "/dashboard/meetings", label: "Meetings", icon: Calendar },
    ],
  },
  {
    label: "Marketing",
    items: [
      { href: "/dashboard/broadcasts", label: "Broadcasts", icon: Send },
      { href: "/dashboard/automations", label: "Follow-ups", icon: Workflow },
      { href: "/dashboard/templates", label: "Templates", icon: FileText },
      { href: "/dashboard/campaigns", label: "Ad Attribution", icon: Megaphone },
    ],
  },
  {
    label: "AI Agent",
    items: [
      { href: "/dashboard/onboarding", label: "AI Onboarding", icon: Sparkles },
      { href: "/dashboard/playbook", label: "Business Playbook", icon: BookOpen },
      { href: "/dashboard/knowledge", label: "Knowledge Base", icon: Database },
    ],
  },
  {
    label: "Workspace",
    items: [
      { href: "/dashboard/team", label: "Team & Access", icon: Shield },
      { href: "/dashboard/settings", label: "Settings", icon: Settings },
    ],
  },
];

const NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

export function AppShell({ children }: { children: React.ReactNode }) {
  useNotificationStream();
  const {
    user,
    organizations,
    activeOrgId,
    activeOrganization,
    setActiveOrgId,
    isAuthenticated,
    isLoading,
    logout,
  } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [isDark, setIsDark] = useState(true);
  const { data: orgMembers } = useOrganizationMembers(activeOrgId);

  const currentOrgMember = orgMembers?.find((m) => m.user_id === user?.id);
  const displayRole =
    user?.role === "ADMIN"
      ? "SuperAdmin"
      : currentOrgMember?.custom_role_name ??
        currentOrgMember?.role ??
        user?.role ??
        "Member";

  const createOrg = useCreateOrganization();
  const [createOrgOpen, setCreateOrgOpen] = useState(false);
  const [orgName, setOrgName] = useState("");
  const [orgIndustry, setOrgIndustry] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [ownerPassword, setOwnerPassword] = useState("");
  const [createdOwnerPwd, setCreatedOwnerPwd] = useState<string | null>(null);
  const [copiedOwnerPwd, setCopiedOwnerPwd] = useState(false);

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    const slug =
      orgName
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/(^-|-$)/g, "") || "workspace";
    const res = await createOrg.mutateAsync({
      name: orgName.trim(),
      slug,
      industry: orgIndustry.trim() || undefined,
      owner_name: ownerName.trim() || undefined,
      owner_email: ownerEmail.trim() || undefined,
      owner_password: ownerPassword.trim() || undefined,
    });
    if (res.owner_temporary_password) {
      setCreatedOwnerPwd(res.owner_temporary_password);
    } else {
      setCreateOrgOpen(false);
    }
    setOrgName("");
    setOrgIndustry("");
    setOwnerName("");
    setOwnerEmail("");
    setOwnerPassword("");
  };

  const toggleTheme = () => {
    const next = !isDark;
    setIsDark(next);
    document.documentElement.classList.toggle("dark", next);
  };

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      router.replace("/login");
    }
  }, [isLoading, isAuthenticated, router]);

  if (isLoading || !isAuthenticated) {
    return (
      <div className="min-h-screen flex bg-background">
        <div className="hidden md:flex w-64 flex-col border-r p-4 space-y-4">
          <Skeleton className="h-10 w-full rounded-lg" />
          <div className="space-y-2 pt-2">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </div>
          <div className="mt-auto">
            <Skeleton className="h-12 w-full rounded-lg" />
          </div>
        </div>
        <div className="flex-1 flex flex-col">
          <div className="h-14 border-b px-6 flex items-center justify-between">
            <Skeleton className="h-5 w-48" />
            <Skeleton className="h-8 w-8 rounded-md" />
          </div>
          <div className="p-6 space-y-6 max-w-5xl w-full">
            <div className="space-y-2">
              <Skeleton className="h-8 w-48" />
              <Skeleton className="h-4 w-80" />
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              <Skeleton className="h-28 w-full rounded-xl" />
              <Skeleton className="h-28 w-full rounded-xl" />
              <Skeleton className="h-28 w-full rounded-xl" />
            </div>
            <Skeleton className="h-64 w-full rounded-xl" />
          </div>
        </div>
      </div>
    );
  }

  const initials =
    user?.name
      ?.split(" ")
      .map((n) => n[0])
      .join("")
      .slice(0, 2)
      .toUpperCase() || "LP";

  const currentNav =
    NAV_ITEMS.find((item) =>
      item.href === "/dashboard"
        ? pathname === "/dashboard"
        : pathname.startsWith(item.href)
    ) ?? NAV_ITEMS[0];

  return (
    <SidebarProvider>
      <Sidebar collapsible="icon">
        <SidebarHeader>
          <SidebarMenu>
            <SidebarMenuItem>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <SidebarMenuButton
                    size="lg"
                    className="data-[state=open]:bg-sidebar-accent data-[state=open]:text-sidebar-accent-foreground"
                  >
                    <div className="flex aspect-square size-8 shrink-0 items-center justify-center rounded-lg bg-brand-gradient text-white shadow-sm">
                      <LeadFlowLogo variant="white" size={22} className="!size-[22px]" />
                    </div>
                    <div className="grid flex-1 text-left text-sm leading-tight">
                      <span className="truncate font-semibold">LeadFlow AI</span>
                      <span className="truncate text-xs text-muted-foreground">
                        {activeOrganization?.name ?? "Default Workspace"}
                      </span>
                    </div>
                    <ChevronsUpDown className="ml-auto size-4" />
                  </SidebarMenuButton>
                </DropdownMenuTrigger>
                <DropdownMenuContent
                  className="w-56"
                  align="start"
                  side="bottom"
                  sideOffset={4}
                >
                  <DropdownMenuLabel className="text-xs text-muted-foreground">
                    Organizations
                  </DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  {organizations.length > 0 ? (
                    organizations.map((org) => (
                      <DropdownMenuItem
                        key={org.id}
                        onClick={() => setActiveOrgId(org.id)}
                        className="gap-2"
                      >
                        <Building2 className="size-4 text-muted-foreground" />
                        <span className="truncate">{org.name}</span>
                        {org.id === activeOrgId && (
                          <span className="ml-auto text-xs text-primary font-medium">
                            Active
                          </span>
                        )}
                      </DropdownMenuItem>
                    ))
                  ) : (
                    <DropdownMenuItem disabled>
                      Default Organization
                    </DropdownMenuItem>
                  )}
                  {user?.role === "ADMIN" && (
                    <>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem
                        onClick={() => {
                          setCreatedOwnerPwd(null);
                          setCreateOrgOpen(true);
                        }}
                        className="gap-2 font-medium"
                      >
                        <Plus className="size-4" />
                        <span>New Organization</span>
                      </DropdownMenuItem>
                    </>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarHeader>

        <SidebarContent>
          {NAV_GROUPS.map((group) => (
          <SidebarGroup key={group.label ?? "home"} className="py-1">
            {group.label && <SidebarGroupLabel>{group.label}</SidebarGroupLabel>}
            <SidebarGroupContent>
              <SidebarMenu className="gap-1">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const active =
                    item.href === "/dashboard"
                      ? pathname === "/dashboard"
                      : pathname.startsWith(item.href);

                  return (
                    <SidebarMenuItem key={item.href}>
                      <SidebarMenuButton
                        asChild
                        isActive={active}
                        tooltip={item.label}
                        className={
                          active
                            ? "bg-gradient-to-r from-[#0052D4]/15 via-[#1A7BFF]/10 to-transparent text-primary font-medium"
                            : undefined
                        }
                      >
                        <Link href={item.href}>
                          <Icon />
                          <span>{item.label}</span>
                        </Link>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  );
                })}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
          ))}
        </SidebarContent>

        <SidebarFooter>
          <SidebarMenu>
            <SidebarMenuItem>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <SidebarMenuButton
                    size="lg"
                    className="data-[state=open]:bg-sidebar-accent data-[state=open]:text-sidebar-accent-foreground"
                  >
                    <Avatar className="h-8 w-8 rounded-lg after:hidden">
                      <AvatarFallback
                        className="rounded-lg text-xs font-semibold text-white"
                        style={{ backgroundColor: getAvatarColor(user?.name) }}
                      >
                        {initials}
                      </AvatarFallback>
                    </Avatar>
                    <div className="grid flex-1 text-left text-sm leading-tight">
                      <span className="truncate font-semibold">{user?.name}</span>
                      <span className="truncate text-xs text-muted-foreground">
                        {user?.email}
                      </span>
                    </div>
                    <ChevronsUpDown className="ml-auto size-4" />
                  </SidebarMenuButton>
                </DropdownMenuTrigger>
                <DropdownMenuContent
                  className="w-56"
                  side="top"
                  align="end"
                  sideOffset={4}
                >
                  <DropdownMenuLabel className="font-normal">
                    <div className="flex flex-col space-y-1">
                      <p className="text-sm font-medium leading-none">
                        {user?.name}
                      </p>
                      <p className="text-xs leading-none text-muted-foreground">
                        Role: {displayRole}
                      </p>
                    </div>
                  </DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={() => router.push("/dashboard/settings")}>
                    <Settings className="mr-2 size-4" />
                    <span>Settings</span>
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    variant="destructive"
                    onClick={() => void logout()}
                  >
                    <LogOut className="mr-2 size-4" />
                    <span>Sign out</span>
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>

      <SidebarInset>
        <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b px-4">
          <div className="flex items-center gap-2">
            <SidebarTrigger className="-ml-1" />
            <Separator
              orientation="vertical"
              className="mr-2 data-[orientation=vertical]:h-4"
            />
            <Breadcrumb>
              <BreadcrumbList>
                <BreadcrumbItem className="hidden md:block">
                  <BreadcrumbLink asChild>
                    <Link href="/dashboard">LeadFlow AI</Link>
                  </BreadcrumbLink>
                </BreadcrumbItem>
                <BreadcrumbSeparator className="hidden md:block" />
                <BreadcrumbItem>
                  <BreadcrumbPage>{currentNav.label}</BreadcrumbPage>
                </BreadcrumbItem>
              </BreadcrumbList>
            </Breadcrumb>
          </div>
          <div className="flex items-center gap-1">
            <NotificationBell />
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleTheme}
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}
            >
              {isDark ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </Button>
          </div>
        </header>
        <div className="flex flex-1 flex-col gap-4 p-4 lg:p-6 max-w-7xl w-full mx-auto">
          <GoogleReconnectBanner />
          {children}
        </div>
      </SidebarInset>

      <ChangePasswordDialog
        open={Boolean(user?.must_change_password)}
        onOpenChange={() => {}}
        forced={Boolean(user?.must_change_password)}
      />

      <Dialog open={createOrgOpen} onOpenChange={setCreateOrgOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Create Organization &amp; Owner</DialogTitle>
            <DialogDescription>
              Provision a new client workspace and optionally create its initial
              Owner account.
            </DialogDescription>
          </DialogHeader>
          {createdOwnerPwd ? (
            <div className="space-y-4">
              <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 space-y-2 text-xs">
                <p className="font-semibold text-sm">
                  Organization &amp; Owner Created!
                </p>
                <p className="text-muted-foreground">
                  Share this initial password with the organization owner (they
                  will be prompted to change it on first login):
                </p>
                <p className="font-mono bg-background border rounded px-2.5 py-1.5 text-sm">
                  {createdOwnerPwd}
                </p>
              </div>
              <DialogFooter>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    void navigator.clipboard.writeText(createdOwnerPwd);
                    setCopiedOwnerPwd(true);
                    setTimeout(() => setCopiedOwnerPwd(false), 2000);
                  }}
                >
                  {copiedOwnerPwd ? (
                    <Check className="mr-1.5 size-4 text-emerald-500" />
                  ) : (
                    <Copy className="mr-1.5 size-4" />
                  )}
                  {copiedOwnerPwd ? "Copied" : "Copy Password"}
                </Button>
                <Button type="button" onClick={() => setCreateOrgOpen(false)}>
                  Done
                </Button>
              </DialogFooter>
            </div>
          ) : (
            <form onSubmit={handleCreateOrg} className="space-y-4">
              <div className="space-y-1.5">
                <Label>Organization Name *</Label>
                <Input
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder="Acme Dental Clinic"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label>Industry</Label>
                <Input
                  value={orgIndustry}
                  onChange={(e) => setOrgIndustry(e.target.value)}
                  placeholder="Healthcare"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label>Owner Name</Label>
                  <Input
                    value={ownerName}
                    onChange={(e) => setOwnerName(e.target.value)}
                    placeholder="Dr. Mehta"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Owner Email</Label>
                  <Input
                    type="email"
                    value={ownerEmail}
                    onChange={(e) => setOwnerEmail(e.target.value)}
                    placeholder="owner@acme.com"
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Initial Password (optional)</Label>
                <Input
                  type="password"
                  value={ownerPassword}
                  onChange={(e) => setOwnerPassword(e.target.value)}
                  placeholder="Auto-generates LeadFlow@XXXX if blank"
                />
              </div>
              <DialogFooter className="pt-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setCreateOrgOpen(false)}
                >
                  Cancel
                </Button>
                <Button type="submit" disabled={createOrg.isPending}>
                  {createOrg.isPending && (
                    <Loader2 className="mr-2 size-4 animate-spin" />
                  )}
                  Create Organization
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </SidebarProvider>
  );
}
