"use client";

import { Suspense, useEffect, useState } from "react";
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  ExternalLink,
  History,
  Loader2,
  Plus,
  Rocket,
  Save,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import {
  usePlaybook,
  usePlaybookVersions,
  usePublishPlaybook,
  useRollbackPlaybook,
  useSavePlaybookDraft,
  useValidatePlaybook,
} from "@/hooks/use-playbook";
import { useImportPortfolioDrive } from "@/hooks/use-onboarding";
import { useCopilotDraftStatus } from "@/hooks/use-copilot";
import { CopilotDrawer } from "@/components/copilot/copilot-drawer";
import { LeadFlowLogo } from "@/components/brand/leadflow-logo";
import type {
  BusinessPolicyItem,
  CommunicationConfig,
  CompanyProfile,
  HandoffConfig,
  PortfolioWorkItem,
  QualificationConfig,
  ServicePricingItem,
} from "@/types/api";
import { formatDateTime } from "@/utils/formatters";
import { PreviewChatPanel } from "@/components/playbook/preview-chat-panel";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent } from "@/components/ui/tabs";
import { ResponsiveTabsList, type ResponsiveTabItem } from "@/components/ui/responsive-tabs";
import { useUrlTab } from "@/hooks/use-url-tab";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";

const PLAYBOOK_TAB_VALUES = [
  "identity",
  "services",
  "portfolio",
  "persona",
  "qualification",
  "policies",
  "knowledge",
  "test",
  "versions",
] as const;

const PLAYBOOK_TABS: ResponsiveTabItem[] = [
  { value: "identity", label: "Identity" },
  { value: "services", label: "Services" },
  { value: "portfolio", label: "Work" },
  { value: "persona", label: "AI Tone" },
  { value: "qualification", label: "Qualification" },
  { value: "policies", label: "Policies" },
  { value: "knowledge", label: "Knowledge" },
  { value: "test", label: "Test AI", icon: <Bot className="h-3.5 w-3.5" /> },
  { value: "versions", label: "Versions", icon: <History className="h-3.5 w-3.5" /> },
];

export default function PlaybookEditorPage() {
  return (
    <Suspense>
      <PlaybookEditorContent />
    </Suspense>
  );
}

function PlaybookEditorContent() {
  const [activeTab, setActiveTab] = useUrlTab(PLAYBOOK_TAB_VALUES, "identity");
  const { data: playbook, isLoading } = usePlaybook();
  const { data: versions } = usePlaybookVersions();
  const saveDraft = useSavePlaybookDraft();
  const validateDraft = useValidatePlaybook();
  const publishPlaybook = usePublishPlaybook();
  const rollbackPlaybook = useRollbackPlaybook();
  const importPortfolio = useImportPortfolioDrive();
  const { data: draftStatus } = useCopilotDraftStatus();

  const [copilotOpen, setCopilotOpen] = useState(false);

  const [portfolioItems, setPortfolioItems] = useState<PortfolioWorkItem[]>([]);
  const [driveUrlInput, setDriveUrlInput] = useState("");
  const [driveServiceInput, setDriveServiceInput] = useState("");

  const [companyProfile, setCompanyProfile] = useState<CompanyProfile>({
    business_name: "",
    industry: "",
    description: "",
    website: "",
    operating_hours: "Mon-Sat 10:00 AM - 7:00 PM",
    locations: [],
    target_customers: "",
  });
  const [services, setServices] = useState<ServicePricingItem[]>([]);
  const [commConfig, setCommConfig] = useState<CommunicationConfig>({
    assistant_name: "AI Assistant",
    tone: "professional, warm, and helpful",
    language_preferences: ["en", "hi", "hinglish"],
    response_length: "concise, 1-3 sentences",
    greeting_style: "Friendly and direct",
    communication_restrictions: [],
  });
  const [qualConfig, setQualConfig] = useState<QualificationConfig>({
    target_fields: [],
    max_questions_per_message: 1,
  });
  const [policies, setPolicies] = useState<BusinessPolicyItem[]>([]);
  const [handoffConfig, setHandoffConfig] = useState<HandoffConfig>({
    triggers: [],
    handoff_message:
      "I will connect you with a specialist from our team right away.",
  });
  const [additionalKnowledge, setAdditionalKnowledge] = useState("");

  useEffect(() => {
    const source = playbook?.draft_version ?? playbook?.active_version;
    if (!source) return;
    setCompanyProfile({
      business_name: source.company_profile?.business_name ?? "",
      industry: source.company_profile?.industry ?? "",
      description: source.company_profile?.description ?? "",
      website: source.company_profile?.website ?? "",
      operating_hours:
        source.company_profile?.operating_hours || "Mon-Sat 10:00 AM - 7:00 PM",
      locations: Array.isArray(source.company_profile?.locations)
        ? source.company_profile.locations
        : [],
      target_customers: source.company_profile?.target_customers ?? "",
    });
    setServices(source.services_and_pricing ?? []);
    setPortfolioItems(source.portfolio_items ?? []);
    setCommConfig({
      assistant_name: source.communication_config?.assistant_name ?? "AI Assistant",
      tone:
        source.communication_config?.tone ?? "professional, warm, and helpful",
      language_preferences: Array.isArray(
        source.communication_config?.language_preferences
      )
        ? source.communication_config.language_preferences
        : ["en", "hi", "hinglish"],
      response_length:
        source.communication_config?.response_length ?? "concise, 1-3 sentences",
      greeting_style:
        source.communication_config?.greeting_style ?? "Friendly and direct",
      communication_restrictions: Array.isArray(
        source.communication_config?.communication_restrictions
      )
        ? source.communication_config.communication_restrictions
        : [],
    });
    setQualConfig({
      target_fields: Array.isArray(source.qualification_config?.target_fields)
        ? source.qualification_config.target_fields
        : [],
      max_questions_per_message:
        source.qualification_config?.max_questions_per_message ?? 1,
    });
    setPolicies(source.business_policies ?? []);
    setHandoffConfig({
      triggers: Array.isArray(source.handoff_config?.triggers)
        ? source.handoff_config.triggers
        : [],
      handoff_message:
        source.handoff_config?.handoff_message ??
        "I will connect you with a specialist from our team right away.",
    });
    setAdditionalKnowledge(source.additional_knowledge ?? "");
  }, [playbook]);

  const handleSaveDraft = async () => {
    await saveDraft.mutateAsync({
      company_profile: companyProfile,
      services_and_pricing: services,
      portfolio_items: portfolioItems,
      communication_config: commConfig,
      qualification_config: qualConfig,
      business_policies: policies,
      handoff_config: handoffConfig,
      additional_knowledge: additionalKnowledge,
    });
  };

  const handleImportDriveLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!driveUrlInput.trim()) {
      toast.error("Paste a Google Drive or portfolio URL first.");
      return;
    }
    await importPortfolio.mutateAsync({
      url: driveUrlInput.trim(),
      service_name: driveServiceInput.trim() || undefined,
      auto_populate_playbook: true,
    });
    setDriveUrlInput("");
    setDriveServiceInput("");
  };

  const handleValidate = async () => {
    const res = await validateDraft.mutateAsync();
    if (res.is_valid) {
      toast.success(
        res.warnings.length > 0
          ? `Valid with ${res.warnings.length} warning(s)`
          : "Playbook draft is valid and ready to publish!"
      );
    } else {
      toast.error(res.errors.join(" • "));
    }
  };

  const handlePublish = async () => {
    await handleSaveDraft();
    await publishPlaybook.mutateAsync();
  };

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-[500px] w-full" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Action Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight">
              Business Playbook
            </h1>
            {playbook?.active_version && (
              <Badge>
                Live v{playbook.active_version.version_number}
              </Badge>
            )}
            {playbook?.draft_version && (
              <Badge variant="secondary">
                Draft v{playbook.draft_version.version_number}
              </Badge>
            )}
          </div>
          <p className="text-sm text-muted-foreground">
            Configure your 7-section AI Playbook, test it in the sandbox, and
            publish atomically.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            onClick={handleValidate}
            disabled={validateDraft.isPending}
          >
            <ShieldCheck className="mr-2 h-4 w-4" />
            Validate
          </Button>
          <Button
            variant="secondary"
            onClick={handleSaveDraft}
            disabled={saveDraft.isPending}
          >
            {saveDraft.isPending ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <Save className="mr-2 h-4 w-4" />
            )}
            Save Draft
          </Button>
          <Button
            onClick={handlePublish}
            disabled={publishPlaybook.isPending || saveDraft.isPending}
          >
            {publishPlaybook.isPending ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <Rocket className="mr-2 h-4 w-4" />
            )}
            Publish Live
          </Button>
        </div>
      </div>

      {/* Draft banner — warns when a draft exists and blocks Copilot edits */}
      {draftStatus?.has_draft && (
        <div className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 dark:border-amber-800 dark:bg-amber-950/30">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
          <div className="flex-1 text-sm">
            <p className="font-medium text-amber-800 dark:text-amber-200">
              Unpublished draft{draftStatus.change_source ? ` (${draftStatus.change_source})` : ""}
            </p>
            <p className="text-amber-700 dark:text-amber-300">
              You have unpublished changes. The AI Copilot cannot apply new edits until you{" "}
              <button
                className="underline underline-offset-2 hover:no-underline"
                onClick={() => void publishPlaybook.mutateAsync()}
              >
                publish
              </button>{" "}
              or discard this draft.
            </p>
          </div>
        </div>
      )}

      {/* Full-Width Playbook Editor + Test AI Tab */}
      <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-4">
        <ResponsiveTabsList
          items={PLAYBOOK_TABS}
          value={activeTab}
          onValueChange={setActiveTab}
          listClassName="flex-wrap h-auto gap-1 justify-start"
          ariaLabel="Playbook sections"
        />

        {/* Section A: Company Profile */}
        <TabsContent value="identity">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Company Identity</CardTitle>
              <CardDescription>
                Core facts about your business, hours, and service areas.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label>Business Name</Label>
                  <Input
                    value={companyProfile.business_name}
                    onChange={(e) =>
                      setCompanyProfile({
                        ...companyProfile,
                        business_name: e.target.value,
                      })
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Industry</Label>
                  <Input
                    value={companyProfile.industry ?? ""}
                    onChange={(e) =>
                      setCompanyProfile({
                        ...companyProfile,
                        industry: e.target.value,
                      })
                    }
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Description</Label>
                <Textarea
                  rows={3}
                  value={companyProfile.description ?? ""}
                  onChange={(e) =>
                    setCompanyProfile({
                      ...companyProfile,
                      description: e.target.value,
                    })
                  }
                />
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label>Website</Label>
                  <Input
                    value={companyProfile.website ?? ""}
                    onChange={(e) =>
                      setCompanyProfile({
                        ...companyProfile,
                        website: e.target.value,
                      })
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Operating Hours</Label>
                  <Input
                    value={companyProfile.operating_hours}
                    onChange={(e) =>
                      setCompanyProfile({
                        ...companyProfile,
                        operating_hours: e.target.value,
                      })
                    }
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Locations (comma-separated)</Label>
                <Input
                  value={companyProfile.locations.join(", ")}
                  onChange={(e) =>
                    setCompanyProfile({
                      ...companyProfile,
                      locations: e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    })
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label>Target Customers</Label>
                <Input
                  value={companyProfile.target_customers ?? ""}
                  onChange={(e) =>
                    setCompanyProfile({
                      ...companyProfile,
                      target_customers: e.target.value,
                    })
                  }
                />
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Section B: Services & Pricing */}
        <TabsContent value="services">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base flex items-center gap-2">
                  Services &amp; Pricing
                  <Badge variant="secondary" className="font-mono text-xs">
                    {services.length}
                  </Badge>
                </CardTitle>
                <CardDescription>
                  Offerings and starting prices the AI can quote.
                </CardDescription>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  setServices([
                    ...services,
                    {
                      name: "New Service",
                      description: "",
                      starting_price: 0,
                      currency: "INR",
                      pricing_conditions: "",
                      included_features: [],
                      exclusions: [],
                    },
                  ])
                }
              >
                <Plus className="mr-1 h-4 w-4" />
                Add Service
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              {services.map((svc, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border p-3.5 space-y-3 bg-muted/20"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Input
                      className="font-medium"
                      value={svc.name}
                      onChange={(e) => {
                        const next = [...services];
                        next[idx] = { ...svc, name: e.target.value };
                        setServices(next);
                      }}
                      placeholder="Service name"
                    />
                    <Button
                      size="icon"
                      variant="ghost"
                      onClick={() =>
                        setServices(services.filter((_, i) => i !== idx))
                      }
                    >
                      <Trash2 className="h-4 w-4 text-destructive" />
                    </Button>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label className="text-xs">Starting Price</Label>
                      <Input
                        type="number"
                        value={svc.starting_price ?? 0}
                        onChange={(e) => {
                          const next = [...services];
                          next[idx] = {
                            ...svc,
                            starting_price: Number(e.target.value),
                          };
                          setServices(next);
                        }}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Currency</Label>
                      <Input
                        value={svc.currency}
                        onChange={(e) => {
                          const next = [...services];
                          next[idx] = { ...svc, currency: e.target.value };
                          setServices(next);
                        }}
                      />
                    </div>
                  </div>
                  <Textarea
                    rows={2}
                    placeholder="Description"
                    value={svc.description ?? ""}
                    onChange={(e) => {
                      const next = [...services];
                      next[idx] = { ...svc, description: e.target.value };
                      setServices(next);
                    }}
                  />
                </div>
              ))}
              {services.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  No services added yet.
                </p>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Section B2: Portfolio & Past Work (Drive links) */}
        <TabsContent value="portfolio" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Process Google Drive / Portfolio Link
              </CardTitle>
              <CardDescription>
                Paste a public Google Drive folder, Doc, or portfolio link.
                We automatically read the files inside and add it so the AI
                can share your work when customers ask.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={handleImportDriveLink}
                className="grid gap-3 sm:grid-cols-12 items-end"
              >
                <div className="sm:col-span-6 space-y-1.5">
                  <Label>Drive / Portfolio URL *</Label>
                  <Input
                    type="url"
                    placeholder="https://drive.google.com/drive/folders/..."
                    value={driveUrlInput}
                    onChange={(e) => setDriveUrlInput(e.target.value)}
                    required
                  />
                </div>
                <div className="sm:col-span-3 space-y-1.5">
                  <Label>Related Service</Label>
                  <Input
                    placeholder="e.g. AI UGC"
                    value={driveServiceInput}
                    onChange={(e) => setDriveServiceInput(e.target.value)}
                  />
                </div>
                <div className="sm:col-span-3">
                  <Button
                    type="submit"
                    className="w-full"
                    disabled={importPortfolio.isPending}
                  >
                    {importPortfolio.isPending && (
                      <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                    )}
                    Process &amp; Add
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base flex items-center gap-2">
                  Portfolio &amp; Past Work
                  <Badge variant="secondary" className="font-mono text-xs">
                    {portfolioItems.length}
                  </Badge>
                </CardTitle>
                <CardDescription>
                  Samples and Drive links the AI shares when customers ask
                  to see your work.
                </CardDescription>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  setPortfolioItems([
                    ...portfolioItems,
                    {
                      title: "New Work Sample",
                      service_name: "",
                      drive_url: "",
                      summary: "",
                      highlights: [],
                    },
                  ])
                }
              >
                <Plus className="mr-1 h-4 w-4" />
                Add Work
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              {portfolioItems.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No portfolio or Drive links added yet.
                </p>
              ) : (
                portfolioItems.map((work, idx) => (
                  <div key={idx} className="rounded-lg border p-4 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <Input
                        className="font-medium"
                        placeholder="Portfolio / Folder Title"
                        value={work.title}
                        onChange={(e) => {
                          const next = [...portfolioItems];
                          next[idx] = { ...work, title: e.target.value };
                          setPortfolioItems(next);
                        }}
                      />
                      <Button
                        size="icon"
                        variant="ghost"
                        className="text-destructive"
                        onClick={() =>
                          setPortfolioItems(
                            portfolioItems.filter((_, i) => i !== idx)
                          )
                        }
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1">
                        <Label className="text-xs">Related Service</Label>
                        <Input
                          placeholder="e.g. AI UGC, Video Editing"
                          value={work.service_name ?? ""}
                          onChange={(e) => {
                            const next = [...portfolioItems];
                            next[idx] = {
                              ...work,
                              service_name: e.target.value,
                            };
                            setPortfolioItems(next);
                          }}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label className="text-xs">
                          Drive / Portfolio Link
                        </Label>
                        <Input
                          placeholder="https://drive.google.com/..."
                          value={work.drive_url}
                          onChange={(e) => {
                            const next = [...portfolioItems];
                            next[idx] = {
                              ...work,
                              drive_url: e.target.value,
                            };
                            setPortfolioItems(next);
                          }}
                        />
                      </div>
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Summary</Label>
                      <Textarea
                        rows={2}
                        placeholder="What work/results are inside this Drive link..."
                        value={work.summary ?? ""}
                        onChange={(e) => {
                          const next = [...portfolioItems];
                          next[idx] = { ...work, summary: e.target.value };
                          setPortfolioItems(next);
                        }}
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <Label className="text-xs">
                          Drive Videos &amp; Files ({(work.items ?? []).length})
                        </Label>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-6 text-xs"
                          onClick={() => {
                            const next = [...portfolioItems];
                            next[idx] = {
                              ...work,
                              items: [
                                ...(work.items ?? []),
                                {
                                  name: "New Video / File",
                                  url: "",
                                  item_type: "video",
                                  notes: "",
                                },
                              ],
                            };
                            setPortfolioItems(next);
                          }}
                        >
                          <Plus className="mr-1 h-3 w-3" />
                          Add Item
                        </Button>
                      </div>
                      {(work.items ?? []).length === 0 ? (
                        <p className="text-xs text-muted-foreground">
                          No individual file/video links extracted yet.
                        </p>
                      ) : (
                        <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                          {(work.items ?? []).map((item, sIdx) => (
                            <div
                              key={sIdx}
                              className="rounded border bg-muted/20 p-2.5 space-y-2"
                            >
                              <div className="flex items-center gap-2">
                                <Badge
                                  variant="outline"
                                  className="text-[10px] uppercase shrink-0"
                                >
                                  {item.item_type || "file"}
                                </Badge>
                                <Input
                                  className="h-7 text-xs font-medium"
                                  placeholder="Video / File Name"
                                  value={item.name}
                                  onChange={(e) => {
                                    const next = [...portfolioItems];
                                    const nextItems = [...(work.items ?? [])];
                                    nextItems[sIdx] = {
                                      ...item,
                                      name: e.target.value,
                                    };
                                    next[idx] = { ...work, items: nextItems };
                                    setPortfolioItems(next);
                                  }}
                                />
                                {item.url && (
                                  <Button
                                    asChild
                                    size="icon"
                                    variant="ghost"
                                    className="h-7 w-7 shrink-0"
                                    title="Open link"
                                  >
                                    <a
                                      href={item.url}
                                      target="_blank"
                                      rel="noreferrer"
                                    >
                                      <ExternalLink className="h-3.5 w-3.5" />
                                    </a>
                                  </Button>
                                )}
                                <Button
                                  type="button"
                                  size="icon"
                                  variant="ghost"
                                  className="h-7 w-7 shrink-0 text-destructive"
                                  onClick={() => {
                                    const next = [...portfolioItems];
                                    next[idx] = {
                                      ...work,
                                      items: (work.items ?? []).filter(
                                        (_, j) => j !== sIdx
                                      ),
                                    };
                                    setPortfolioItems(next);
                                  }}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                              <div className="grid gap-2 sm:grid-cols-2">
                                <Input
                                  className="h-7 text-xs font-mono"
                                  placeholder="https://drive.google.com/file/d/..."
                                  value={item.url}
                                  onChange={(e) => {
                                    const next = [...portfolioItems];
                                    const nextItems = [...(work.items ?? [])];
                                    nextItems[sIdx] = {
                                      ...item,
                                      url: e.target.value,
                                    };
                                    next[idx] = { ...work, items: nextItems };
                                    setPortfolioItems(next);
                                  }}
                                />
                                <Input
                                  className="h-7 text-xs"
                                  placeholder="Short description / notes"
                                  value={item.notes ?? ""}
                                  onChange={(e) => {
                                    const next = [...portfolioItems];
                                    const nextItems = [...(work.items ?? [])];
                                    nextItems[sIdx] = {
                                      ...item,
                                      notes: e.target.value,
                                    };
                                    next[idx] = { ...work, items: nextItems };
                                    setPortfolioItems(next);
                                  }}
                                />
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Section C: AI Persona */}
        <TabsContent value="persona">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                AI Assistant Behavior &amp; Tone
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label>Assistant Name</Label>
                  <Input
                    value={commConfig.assistant_name}
                    onChange={(e) =>
                      setCommConfig({
                        ...commConfig,
                        assistant_name: e.target.value,
                      })
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Response Length</Label>
                  <Input
                    value={commConfig.response_length}
                    onChange={(e) =>
                      setCommConfig({
                        ...commConfig,
                        response_length: e.target.value,
                      })
                    }
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Tone</Label>
                <Input
                  value={commConfig.tone}
                  onChange={(e) =>
                    setCommConfig({ ...commConfig, tone: e.target.value })
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label>Languages (comma-separated)</Label>
                <Input
                  value={commConfig.language_preferences.join(", ")}
                  onChange={(e) =>
                    setCommConfig({
                      ...commConfig,
                      language_preferences: e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    })
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label>Restrictions (one per line)</Label>
                <Textarea
                  rows={6}
                  value={commConfig.communication_restrictions.join("\n")}
                  onChange={(e) =>
                    setCommConfig({
                      ...commConfig,
                      communication_restrictions: e.target.value.split("\n"),
                    })
                  }
                  onBlur={(e) =>
                    setCommConfig({
                      ...commConfig,
                      communication_restrictions: e.target.value
                        .split("\n")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    })
                  }
                />
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Section D: Qualification */}
        <TabsContent value="qualification">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base">
                  Qualification Goals
                </CardTitle>
                <CardDescription>
                  Information the AI must collect from leads.
                </CardDescription>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  setQualConfig({
                    ...qualConfig,
                    target_fields: [
                      ...qualConfig.target_fields,
                      {
                        name: "custom_field",
                        type: "TEXT",
                        required: true,
                        prompt: "",
                        options: [],
                      },
                    ],
                  })
                }
              >
                <Plus className="mr-1 h-4 w-4" />
                Add Field
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5 max-w-xs">
                <Label>Max Questions Per Message (1–3)</Label>
                <Input
                  type="number"
                  min={1}
                  max={3}
                  value={qualConfig.max_questions_per_message}
                  onChange={(e) =>
                    setQualConfig({
                      ...qualConfig,
                      max_questions_per_message: Math.min(
                        3,
                        Math.max(1, Number(e.target.value) || 1)
                      ),
                    })
                  }
                />
              </div>
              {qualConfig.target_fields.map((field, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border p-3 space-y-2 bg-muted/20"
                >
                  <div className="flex items-center gap-2">
                    <Input
                      value={field.name}
                      placeholder="Field key (e.g. budget)"
                      onChange={(e) => {
                        const next = [...qualConfig.target_fields];
                        next[idx] = { ...field, name: e.target.value };
                        setQualConfig({
                          ...qualConfig,
                          target_fields: next,
                        });
                      }}
                    />
                    <Button
                      size="icon"
                      variant="ghost"
                      onClick={() =>
                        setQualConfig({
                          ...qualConfig,
                          target_fields: qualConfig.target_fields.filter(
                            (_, i) => i !== idx
                          ),
                        })
                      }
                    >
                      <Trash2 className="h-4 w-4 text-destructive" />
                    </Button>
                  </div>
                  <Input
                    value={field.prompt ?? ""}
                    placeholder="Question prompt to ask customer"
                    onChange={(e) => {
                      const next = [...qualConfig.target_fields];
                      next[idx] = { ...field, prompt: e.target.value };
                      setQualConfig({ ...qualConfig, target_fields: next });
                    }}
                  />
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Section E & F: Policies & Handoff */}
        <TabsContent value="policies" className="space-y-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div className="flex items-center gap-2">
                <CardTitle className="text-base">
                  FAQs &amp; Business Policies
                </CardTitle>
                <Badge variant="secondary" className="font-mono text-xs">
                  {policies.length}
                </Badge>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  setPolicies([...policies, { topic: "", policy: "" }])
                }
              >
                <Plus className="mr-1 h-4 w-4" />
                Add Policy
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              {policies.map((pol, idx) => (
                <div key={idx} className="rounded border p-3 space-y-2">
                  <div className="flex gap-2">
                    <Input
                      placeholder="Topic (e.g. Refund Policy)"
                      value={pol.topic}
                      onChange={(e) => {
                        const next = [...policies];
                        next[idx] = { ...pol, topic: e.target.value };
                        setPolicies(next);
                      }}
                    />
                    <Button
                      size="icon"
                      variant="ghost"
                      onClick={() =>
                        setPolicies(policies.filter((_, i) => i !== idx))
                      }
                    >
                      <Trash2 className="h-4 w-4 text-destructive" />
                    </Button>
                  </div>
                  <Textarea
                    rows={2}
                    placeholder="Policy details..."
                    value={pol.policy}
                    onChange={(e) => {
                      const next = [...policies];
                      next[idx] = { ...pol, policy: e.target.value };
                      setPolicies(next);
                    }}
                  />
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Human Handoff Rules</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-1.5">
                <Label>Triggers (one per line)</Label>
                <Textarea
                  rows={3}
                  value={handoffConfig.triggers.join("\n")}
                  onChange={(e) =>
                    setHandoffConfig({
                      ...handoffConfig,
                      triggers: e.target.value
                        .split("\n")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    })
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label>Handoff Reply Message</Label>
                <Input
                  value={handoffConfig.handoff_message}
                  onChange={(e) =>
                    setHandoffConfig({
                      ...handoffConfig,
                      handoff_message: e.target.value,
                    })
                  }
                />
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Section G: Additional Knowledge */}
        <TabsContent value="knowledge">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Additional Knowledge (Markdown)
              </CardTitle>
              <CardDescription>
                Imported websites, documents, and custom notes appear here.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Textarea
                rows={14}
                className="font-mono text-xs"
                value={additionalKnowledge}
                onChange={(e) => setAdditionalKnowledge(e.target.value)}
                placeholder="# Extra business context, FAQs, case studies..."
              />
            </CardContent>
          </Card>
        </TabsContent>

        {/* Version History & Rollback */}
        <TabsContent value="versions">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Playbook Version History
              </CardTitle>
              <CardDescription>
                Roll back instantly to any previously published snapshot.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {(versions ?? []).map((v) => {
                const sourceColors: Record<string, string> = {
                  MANUAL: "bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300",
                  IMPORT: "bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-300",
                  COPILOT: "bg-primary/10 text-primary",
                  ROLLBACK: "bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-300",
                };
                const src = (v as typeof v & { change_source?: string; change_summary?: string }).change_source;
                const summary = (v as typeof v & { change_source?: string; change_summary?: string }).change_summary;
                return (
                  <div
                    key={v.id}
                    className="flex items-center justify-between rounded-lg border p-3"
                  >
                    <div className="space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-sm">
                          Version {v.version_number}
                        </span>
                        <Badge
                          variant={v.status === "PUBLISHED" ? "default" : "outline"}
                        >
                          {v.status}
                        </Badge>
                        {src && (
                          <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold ${sourceColors[src] ?? "bg-muted text-muted-foreground"}`}>
                            {src}
                          </span>
                        )}
                      </div>
                      {summary && (
                        <p className="text-xs text-muted-foreground">{summary}</p>
                      )}
                      <p className="text-xs text-muted-foreground">
                        Created {formatDateTime(v.created_at)}
                      </p>
                    </div>
                    {v.status !== "PUBLISHED" && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={rollbackPlaybook.isPending}
                        onClick={() => void rollbackPlaybook.mutateAsync(v.id)}
                      >
                        <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" />
                        Restore
                      </Button>
                    )}
                  </div>
                );
              })}
            </CardContent>
          </Card>
        </TabsContent>
        {/* Live AI Preview Chat */}
        <TabsContent value="test">
          <PreviewChatPanel />
        </TabsContent>
      </Tabs>

      {/* Floating AI Copilot launcher */}
      {!copilotOpen && (
        <button
          type="button"
          onClick={() => setCopilotOpen(true)}
          aria-label="Open AI Copilot"
          title="AI Copilot"
          className="bg-brand-gradient fixed bottom-6 right-6 z-40 flex size-11 items-center justify-center rounded-xl text-white shadow-md transition-transform duration-150 hover:-translate-y-0.5 active:translate-y-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background cursor-pointer"
        >
          <LeadFlowLogo variant="white" size={22} />
        </button>
      )}

      {/* Copilot Drawer */}
      <CopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
        onApplied={() => setCopilotOpen(false)}
      />
    </div>
  );
}
