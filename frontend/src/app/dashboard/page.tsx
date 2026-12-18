"use client";

import Link from "next/link";
import {
  Activity,
  BookOpen,
  Bot,
  CheckCircle2,
  Circle,
  Flame,
  MessageSquare,
  Sparkles,
  TrendingUp,
  UserCheck,
  Users,
} from "lucide-react";
import {
  useAIUsageMetrics,
  useDashboardOverview,
  useLeadStatusBreakdown,
  useLeadTemperatureBreakdown,
} from "@/hooks/use-dashboard";
import { useOrganizationChannels } from "@/hooks/use-organizations";
import { usePlaybook } from "@/hooks/use-playbook";
import { useAuth } from "@/context/auth-context";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { WhatsAppSpendCard } from "@/components/messaging/whatsapp-spend-card";
import { getStatusColorClass, getTemperatureColorClass } from "@/utils/formatters";

export default function DashboardOverviewPage() {
  const { activeOrgId, activeOrganization } = useAuth();
  const { data: overview, isLoading: loadingOverview } =
    useDashboardOverview();
  const { data: statuses } = useLeadStatusBreakdown();
  const { data: temps } = useLeadTemperatureBreakdown();
  const { data: aiUsage } = useAIUsageMetrics();
  const { data: playbook } = usePlaybook();
  const { data: channels } = useOrganizationChannels(activeOrgId);

  const sourcePlaybook = playbook?.active_version ?? playbook?.draft_version;
  const hasKnowledgeOrServices = Boolean(
    (sourcePlaybook?.services_and_pricing?.length ?? 0) > 0 ||
    (sourcePlaybook?.additional_knowledge?.trim().length ?? 0) > 0 ||
    (sourcePlaybook?.company_profile?.description?.trim().length ?? 0) > 0 ||
    (sourcePlaybook?.business_policies?.length ?? 0) > 0
  );

  const checklistItems = [
    {
      label: "Workspace created",
      done: Boolean(activeOrganization),
      href: "/dashboard/onboarding",
    },
    {
      label: "Business knowledge & services configured",
      done: hasKnowledgeOrServices,
      href: "/dashboard/onboarding",
    },
    {
      label: "WhatsApp Cloud channel linked",
      done: (channels?.length ?? 0) > 0,
      href: "/dashboard/onboarding",
    },
    {
      label: "Playbook published live",
      done: Boolean(playbook?.active_version),
      href: "/dashboard/playbook",
    },
  ];
  const allSetupDone = checklistItems.every((item) => item.done);

  const kpis = [
    {
      label: "Total Leads",
      value: overview?.total_leads ?? 0,
      sub: `${overview?.new_leads ?? 0} new`,
      icon: Users,
    },
    {
      label: "Qualified Leads",
      value: overview?.qualified_leads ?? 0,
      sub: `${overview?.hot_leads ?? 0} hot leads`,
      icon: Flame,
    },
    {
      label: "Human Handoffs",
      value: overview?.human_handoffs ?? 0,
      sub: `${overview?.follow_up_required ?? 0} follow-up`,
      icon: UserCheck,
    },
    {
      label: "Conversion Rate",
      value: `${(overview?.conversion_rate ?? 0).toFixed(1)}%`,
      sub: `${overview?.ai_messages_sent ?? 0} AI messages sent`,
      icon: TrendingUp,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            {activeOrganization?.name ?? "Dashboard Overview"}
          </h1>
          <p className="text-sm text-muted-foreground">
            Monitor WhatsApp AI performance, lead qualification, and playbook
            status.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="/dashboard/onboarding"
            className={buttonVariants({ variant: "outline" })}
          >
            <Sparkles className="mr-2 h-4 w-4" />
            AI Onboarding
          </Link>
          <Link href="/dashboard/playbook" className={buttonVariants()}>
            <BookOpen className="mr-2 h-4 w-4" />
            Edit Playbook
          </Link>
        </div>
      </div>

      {/* Onboarding Checklist (shown until workspace setup is complete) */}
      {!allSetupDone && (
        <Card className="border-primary/25 bg-gradient-to-br from-[#0052D4]/12 via-[#1A7BFF]/6 to-transparent">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle className="text-base">
                  Complete Your Workspace Setup
                </CardTitle>
                <CardDescription>
                  Finish these steps to start qualifying WhatsApp leads
                  automatically.
                </CardDescription>
              </div>
              <Link href="/dashboard/onboarding" className={buttonVariants({ size: "sm" })}>
                Continue Setup
              </Link>
            </div>
          </CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {checklistItems.map((item) => (
              <Link
                key={item.label}
                href={item.href}
                className="flex items-center gap-2 rounded-md border bg-card px-3 py-2 text-xs font-medium hover:bg-muted/50 transition-colors"
              >
                {item.done ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                ) : (
                  <Circle className="h-4 w-4 text-muted-foreground shrink-0" />
                )}
                <span className={item.done ? "line-through text-muted-foreground" : ""}>
                  {item.label}
                </span>
              </Link>
            ))}
          </CardContent>
        </Card>
      )}

      {/* KPI Grid */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <Card key={kpi.label}>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  {kpi.label}
                </CardTitle>
                <Icon className="h-4 w-4 text-muted-foreground" />
              </CardHeader>
              <CardContent>
                {loadingOverview ? (
                  <Skeleton className="h-8 w-20" />
                ) : (
                  <>
                    <div className="text-2xl font-bold">{kpi.value}</div>
                    <p className="text-xs text-muted-foreground mt-1">
                      {kpi.sub}
                    </p>
                  </>
                )}
              </CardContent>
            </Card>
          );
        })}
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {/* Active Playbook Status */}
        <Card className="border-primary/20 bg-gradient-to-br from-[#0052D4]/10 via-transparent to-[#1A7BFF]/5">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <Bot className="h-4 w-4" />
              Active Business Playbook
            </CardTitle>
            <CardDescription>
              Live configuration driving WhatsApp AI replies
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {playbook?.active_version ? (
              <>
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium">
                    {playbook.active_version.company_profile.business_name}
                  </span>
                  <Badge>v{playbook.active_version.version_number} Live</Badge>
                </div>
                <p className="text-xs text-muted-foreground">
                  {playbook.active_version.company_profile.industry ||
                    "Industry not set"}
                </p>
                <div className="text-xs space-y-1 pt-2 border-t">
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Services</span>
                    <span className="font-medium">
                      {playbook.active_version.services_and_pricing.length}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">
                      Qualification Goals
                    </span>
                    <span className="font-medium">
                      {
                        playbook.active_version.qualification_config
                          .target_fields.length
                      }
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Draft Pending</span>
                    <span className="font-medium">
                      {playbook.draft_version
                        ? `v${playbook.draft_version.version_number}`
                        : "None"}
                    </span>
                  </div>
                </div>
              </>
            ) : (
              <p className="text-sm text-muted-foreground">
                No published playbook yet. Run AI Onboarding to set up your
                business.
              </p>
            )}
          </CardContent>
        </Card>

        {/* Lead Temperature & Status */}
        <Card className="border-primary/20 bg-gradient-to-br from-[#0052D4]/10 via-transparent to-[#1A7BFF]/5">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <Activity className="h-4 w-4" />
              Lead Pipeline Breakdown
            </CardTitle>
            <CardDescription>Distribution by status &amp; intent</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {(!temps || temps.length === 0) &&
              (!statuses || statuses.length === 0) ? (
              <div className="flex flex-col items-center justify-center py-6 text-center text-xs text-muted-foreground">
                <p className="font-medium text-foreground/80">No data yet</p>
                <p className="mt-1">
                  Lead intent and status breakdown will appear here once leads
                  arrive.
                </p>
              </div>
            ) : (
              <>
                {(temps ?? []).length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {(temps ?? []).map((t) => (
                      <span
                        key={t.key}
                        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${getTemperatureColorClass(
                          t.key
                        )}`}
                      >
                        {t.key}: {t.count}
                      </span>
                    ))}
                  </div>
                )}
                {(statuses ?? []).length > 0 && (
                  <div className="space-y-2 pt-2 border-t">
                    {(statuses ?? []).slice(0, 5).map((s) => (
                      <div
                        key={s.key}
                        className="flex items-center justify-between text-xs"
                      >
                        <span
                          className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${getStatusColorClass(
                            s.key
                          )}`}
                        >
                          {s.key}
                        </span>
                        <span className="font-medium">
                          {s.count} ({s.percentage.toFixed(0)}%)
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>

        {/* AI Engine Telemetry */}
        <Card className="border-primary/20 bg-gradient-to-br from-[#0052D4]/10 via-transparent to-[#1A7BFF]/5">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <MessageSquare className="h-4 w-4" />
              {aiUsage?.provider === "anthropic"
                ? "Claude AI Usage"
                : aiUsage?.provider === "openai"
                  ? "OpenAI Usage"
                  : aiUsage?.provider === "openai_compatible"
                    ? "Custom AI Usage"
                    : "Gemini AI Usage"}
            </CardTitle>
            <CardDescription>
              Model: {aiUsage?.model ?? "—"}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Total AI Runs</span>
              <span className="font-medium">{aiUsage?.total_ai_runs ?? 0}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Input Tokens</span>
              <span className="font-medium">
                {(aiUsage?.total_input_tokens ?? 0).toLocaleString()}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Output Tokens</span>
              <span className="font-medium">
                {(aiUsage?.total_output_tokens ?? 0).toLocaleString()}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Avg Latency</span>
              <span className="font-medium">
                {(aiUsage?.average_latency_seconds ?? 0).toFixed(2)}s
              </span>
            </div>
            <div className="flex justify-between pt-2 border-t">
              <span className="text-muted-foreground">Estimated Cost</span>
              <span className="font-semibold">
                ${(aiUsage?.total_estimated_cost_usd ?? 0).toFixed(4)}
              </span>
            </div>
          </CardContent>
        </Card>

        <WhatsAppSpendCard />
      </div>
    </div>
  );
}
