"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileText,
  Globe,
  Loader2,
  Phone,
  Rocket,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { toast } from "sonner";
import { API_ENDPOINTS } from "@/constants";
import { apiClient } from "@/lib/axios";
import { useAuth } from "@/context/auth-context";
import {
  useExtractFromDescription,
  useImportFile,
  useImportText,
  useImportWebsite,
  usePopulatePlaybookFromSource,
} from "@/hooks/use-onboarding";
import {
  useOrganizationChannels,
  useRegisterChannel,
} from "@/hooks/use-organizations";
import {
  useConnectMetaChannel,
  useConnectMetaOAuth,
  useMetaStatus,
  useRemoveMetaChannel,
} from "@/hooks/use-meta";
import {
  usePlaybook,
  usePublishPlaybook,
  useSavePlaybookDraft,
  useValidatePlaybook,
} from "@/hooks/use-playbook";
import type {
  CompanyProfile,
  KnowledgeSourceResponse,
  PlainLanguageExtractResponse,
} from "@/types/api";
import { PreviewChatPanel } from "@/components/playbook/preview-chat-panel";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

const STEPS = [
  { id: 1, title: "Business Profile", icon: Building2 },
  { id: 2, title: "AI Knowledge", icon: Sparkles },
  { id: 3, title: "Connect WhatsApp", icon: Phone },
  { id: 4, title: "Test & Go Live", icon: Rocket },
] as const;

const SAMPLE_TEMPLATES = [
  {
    label: "Dental Clinic",
    text: "We are Glow Dental Studio in Bandra, Mumbai. Open Mon-Sat 10 AM - 8 PM. Services: Teeth Whitening starting at ₹8,000, Invisalign Clear Aligners from ₹95,000, and Dental Implants from ₹25,000. Keep replies warm, polite, and concise (1-2 sentences). Ask what treatment they need and their preferred timeline.",
  },
  {
    label: "Real Estate",
    text: "We are Skyline Properties in Pune specializing in 2BHK and 3BHK luxury apartments in Baner and Wakad starting from ₹85 Lakhs. Office hours 9:30 AM - 7:30 PM daily. Ask prospects for preferred BHK configuration, budget range, and when they want to schedule a site visit.",
  },
  {
    label: "Marketing Agency",
    text: "We are LeadPilot Digital, a performance marketing and Next.js web development agency serving SMBs across India. Website development starts at ₹35,000 and Meta/Google Ads retainers start at ₹25,000/month. Ask what service they need, approximate budget, and target launch date.",
  },
];

export default function OnboardingWizardPage() {
  const router = useRouter();
  const { activeOrgId, activeOrganization, isLoading: authLoading } = useAuth();
  const { data: playbook, isLoading: loadingPlaybook } = usePlaybook();
  const { data: channels } = useOrganizationChannels(activeOrgId);

  const saveDraft = useSavePlaybookDraft();
  const validateDraft = useValidatePlaybook();
  const publishPlaybook = usePublishPlaybook();
  const registerChannel = useRegisterChannel(activeOrgId);

  const extractMutation = useExtractFromDescription();
  const websiteMutation = useImportWebsite();
  const populateFromSource = usePopulatePlaybookFromSource();
  const textMutation = useImportText();
  const fileMutation = useImportFile();

  const [step, setStep] = useState(1);
  const [knowledgeTab, setKnowledgeTab] = useState("describe");

  // Step 1 state
  const [profile, setProfile] = useState<CompanyProfile>({
    business_name: "",
    industry: "",
    description: "",
    website: "",
    operating_hours: "Mon-Sat 10:00 AM - 7:00 PM",
    locations: [],
    target_customers: "",
  });

  // Step 2 state
  const [description, setDescription] = useState("");
  const [extracted, setExtracted] =
    useState<PlainLanguageExtractResponse | null>(null);
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [websiteTitle, setWebsiteTitle] = useState("");
  const [maxPages, setMaxPages] = useState("10");
  const [crawledResult, setCrawledResult] =
    useState<KnowledgeSourceResponse | null>(null);
  const [rawTitle, setRawTitle] = useState("");
  const [rawContent, setRawContent] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  // Step 3 state
  const { data: metaStatus } = useMetaStatus();
  const connectMetaOAuth = useConnectMetaOAuth();
  const connectMetaChannel = useConnectMetaChannel();
  const removeMetaChannel = useRemoveMetaChannel();
  const [showManualChannel, setShowManualChannel] = useState(false);
  const [phoneNumberId, setPhoneNumberId] = useState("1372016022671262");
  const [wabaId, setWabaId] = useState("1867694584400524");
  const [displayPhone, setDisplayPhone] = useState("+1 555-179-8304");

  useEffect(() => {
    const src = playbook?.draft_version ?? playbook?.active_version;
    if (src?.company_profile) {
      const resolvedWebsite =
        src.company_profile.website || activeOrganization?.website || "";
      setProfile({
        business_name:
          src.company_profile.business_name ||
          activeOrganization?.name ||
          "",
        industry:
          src.company_profile.industry ||
          activeOrganization?.industry ||
          "",
        description: src.company_profile.description ?? "",
        website: resolvedWebsite,
        operating_hours:
          src.company_profile.operating_hours || "Mon-Sat 10:00 AM - 7:00 PM",
        locations: Array.isArray(src.company_profile.locations)
          ? src.company_profile.locations
          : [],
        target_customers: src.company_profile.target_customers ?? "",
      });
      if (resolvedWebsite) {
        setWebsiteUrl((prev) => prev || resolvedWebsite);
      }
    } else if (activeOrganization) {
      const orgWebsite = activeOrganization.website || "";
      setProfile((prev) => ({
        ...prev,
        business_name: prev.business_name || activeOrganization.name,
        industry: prev.industry || activeOrganization.industry || "",
        website: prev.website || orgWebsite,
      }));
      if (orgWebsite) {
        setWebsiteUrl((prev) => prev || orgWebsite);
      }
    }
  }, [playbook, activeOrganization]);

  const currentKnowledge =
    playbook?.draft_version?.additional_knowledge ??
    playbook?.active_version?.additional_knowledge ??
    "";

  const handleSaveProfileNext = async (e: React.FormEvent) => {
    e.preventDefault();
    if (profile.business_name.trim().length < 2) {
      toast.error("Please enter your business name.");
      return;
    }
    await saveDraft.mutateAsync({ company_profile: profile });
    if (profile.website?.trim()) {
      setWebsiteUrl((prev) => prev || profile.website!.trim());
    }
    setStep(2);
  };

  const handleExtract = async (e: React.FormEvent) => {
    e.preventDefault();
    if (description.trim().length < 20) {
      toast.error("Please enter at least 20 characters.");
      return;
    }
    const res = await extractMutation.mutateAsync(description.trim());
    setExtracted(res);
  };

  const handleApplyExtracted = async () => {
    if (!extracted) return;
    await saveDraft.mutateAsync(extracted.suggested_draft);
    setStep(3);
  };

  const appendKnowledge = async (title: string, text: string) => {
    const merged = [currentKnowledge, `## ${title}\n${text}`]
      .filter(Boolean)
      .join("\n\n");
    await saveDraft.mutateAsync({ additional_knowledge: merged });
  };

  const handleWebsiteImport = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await websiteMutation.mutateAsync({
      url: websiteUrl.trim(),
      title: websiteTitle.trim() || undefined,
      max_pages: Number(maxPages) || 10,
      max_depth: 2,
      auto_populate_playbook: true,
    });
    setCrawledResult(res);
  };

  const handleDownloadMarkdown = async (source: KnowledgeSourceResponse) => {
    try {
      const { data } = await apiClient.get<Blob>(
        API_ENDPOINTS.KNOWLEDGE_IMPORT.MARKDOWN(source.id),
        {
          params: activeOrgId ? { organization_id: activeOrgId } : undefined,
          responseType: "blob",
        }
      );
      const url = window.URL.createObjectURL(data);
      const a = document.createElement("a");
      a.href = url;
      a.download = source.original_filename || "website-knowledge.md";
      a.click();
      window.URL.revokeObjectURL(url);
    } catch {
      toast.error("Failed to download Markdown file");
    }
  };

  const handleExtractFromWebsiteMd = async () => {
    if (!crawledResult) return;
    const res = await populateFromSource.mutateAsync(crawledResult.id);
    setCrawledResult(res);
  };

  const handleTextImport = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await textMutation.mutateAsync({
      title: rawTitle.trim(),
      content: rawContent.trim(),
    });
    await appendKnowledge(res.title, res.extracted_content);
    setRawTitle("");
    setRawContent("");
  };

  const handleFileUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      toast.error("Choose a PDF, DOCX, TXT, or Markdown file first.");
      return;
    }
    const res = await fileMutation.mutateAsync(selectedFile);
    await appendKnowledge(res.title, res.extracted_content);
    setSelectedFile(null);
  };

  const handleRegisterChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrgId) {
      toast.error("No active organization selected.");
      return;
    }
    await registerChannel.mutateAsync({
      phone_number_id: phoneNumberId.trim(),
      waba_id: wabaId.trim() || undefined,
      display_phone_number: displayPhone.trim() || undefined,
    });
    setPhoneNumberId("");
    setWabaId("");
    setDisplayPhone("");
  };

  const handleValidateAndPublish = async () => {
    const check = await validateDraft.mutateAsync();
    if (!check.is_valid) {
      toast.error(check.errors.join(" • "));
      return;
    }
    await publishPlaybook.mutateAsync();
    router.push("/dashboard");
  };

  if (authLoading || (loadingPlaybook && !playbook)) {
    return (
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 rounded-xl border border-primary/20 bg-gradient-to-r from-[#0052D4]/12 via-[#1A7BFF]/6 to-transparent p-5">
          <div className="space-y-2">
            <Skeleton className="h-8 w-56" />
            <Skeleton className="h-4 w-80" />
          </div>
          <Skeleton className="h-9 w-44" />
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Skeleton className="h-16 w-full rounded-lg" />
          <Skeleton className="h-16 w-full rounded-lg" />
          <Skeleton className="h-16 w-full rounded-lg" />
          <Skeleton className="h-16 w-full rounded-lg" />
        </div>
        <Skeleton className="h-[420px] w-full rounded-xl" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 rounded-xl border border-primary/20 bg-gradient-to-r from-[#0052D4]/12 via-[#1A7BFF]/6 to-transparent p-5">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Guided Business Setup
          </h1>
          <p className="text-sm text-muted-foreground">
            Complete these 4 steps to configure, test, and launch your WhatsApp
            AI assistant.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => router.push("/dashboard/playbook")}
        >
          Advanced Playbook Editor
        </Button>
      </div>

      {/* Stepper Bar */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {STEPS.map((item) => {
          const Icon = item.icon;
          const isCurrent = step === item.id;
          const isCompleted = step > item.id;

          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setStep(item.id)}
              className={cn(
                "flex items-center gap-3 rounded-lg border p-3 text-left transition-colors",
                isCurrent
                  ? "border-primary bg-primary/5"
                  : isCompleted
                    ? "border-emerald-500/40 bg-emerald-500/5"
                    : "bg-card hover:bg-muted/40"
              )}
            >
              <div
                className={cn(
                  "flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
                  isCurrent
                    ? "bg-primary text-primary-foreground"
                    : isCompleted
                      ? "bg-emerald-600 text-white"
                      : "bg-muted text-muted-foreground"
                )}
              >
                {isCompleted ? (
                  <Check className="h-4 w-4" />
                ) : (
                  <Icon className="h-4 w-4" />
                )}
              </div>
              <div className="min-w-0">
                <p className="text-[11px] text-muted-foreground">
                  Step {item.id}
                </p>
                <p className="text-sm font-medium truncate">{item.title}</p>
              </div>
            </button>
          );
        })}
      </div>

      {/* STEP 1: Business Profile */}
      {step === 1 && (
        <Card>
          <CardHeader>
            <CardTitle>Step 1: Business Identity</CardTitle>
            <CardDescription>
              Centralized identity synced with Workspace Settings &amp; Business
              Playbook — enter once and it pre-fills across the app.
            </CardDescription>
          </CardHeader>
          <form onSubmit={handleSaveProfileNext} className="space-y-4">
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label>Business Name *</Label>
                  <Input
                    value={profile.business_name}
                    onChange={(e) =>
                      setProfile({ ...profile, business_name: e.target.value })
                    }
                    placeholder="e.g. Glow Dental Studio"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Industry</Label>
                  <Input
                    value={profile.industry ?? ""}
                    onChange={(e) =>
                      setProfile({ ...profile, industry: e.target.value })
                    }
                    placeholder="e.g. Healthcare / Dental"
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Short Overview</Label>
                <Textarea
                  rows={3}
                  value={profile.description ?? ""}
                  onChange={(e) =>
                    setProfile({ ...profile, description: e.target.value })
                  }
                  placeholder="What does your business do and who do you help?"
                />
              </div>
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-1.5">
                  <Label>Website</Label>
                  <Input
                    value={profile.website ?? ""}
                    onChange={(e) =>
                      setProfile({ ...profile, website: e.target.value })
                    }
                    placeholder="https://example.com"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Operating Hours</Label>
                  <Input
                    value={profile.operating_hours}
                    onChange={(e) =>
                      setProfile({
                        ...profile,
                        operating_hours: e.target.value,
                      })
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Cities / Locations</Label>
                  <Input
                    value={(profile.locations ?? []).join(", ")}
                    onChange={(e) =>
                      setProfile({
                        ...profile,
                        locations: e.target.value
                          .split(",")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }
                    placeholder="Mumbai, Pune"
                  />
                </div>
              </div>
            </CardContent>
            <CardFooter className="justify-end">
              <Button type="submit" disabled={saveDraft.isPending}>
                {saveDraft.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                Save &amp; Continue
                <ArrowRight className="ml-2 h-4 w-4" />
              </Button>
            </CardFooter>
          </form>
        </Card>
      )}

      {/* STEP 2: Knowledge & AI Setup */}
      {step === 2 && (
        <div className="space-y-4">
          <Tabs
            value={knowledgeTab}
            onValueChange={setKnowledgeTab}
            className="space-y-4"
          >
            <TabsList className="grid w-full grid-cols-3 max-w-xl">
              <TabsTrigger value="describe" className="gap-2">
                <Sparkles className="h-4 w-4" />
                <span>Describe Business</span>
              </TabsTrigger>
              <TabsTrigger value="website" className="gap-2">
                <Globe className="h-4 w-4" />
                <span>Import Website</span>
              </TabsTrigger>
              <TabsTrigger value="docs" className="gap-2">
                <FileText className="h-4 w-4" />
                <span>Upload Docs / Text</span>
              </TabsTrigger>
            </TabsList>

            <TabsContent value="describe" className="space-y-4">
              <Card>
                <CardHeader>
                  <CardTitle>Describe Your Services, Pricing &amp; Goals</CardTitle>
                  <CardDescription>
                    Write naturally — Gemini will structure your services,
                    prices, AI tone, and lead qualification questions.
                  </CardDescription>
                </CardHeader>
                <form onSubmit={handleExtract} className="space-y-4">
                  <CardContent className="space-y-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs text-muted-foreground">
                        Quick templates:
                      </span>
                      {SAMPLE_TEMPLATES.map((tpl) => (
                        <Button
                          key={tpl.label}
                          type="button"
                          size="sm"
                          variant="outline"
                          className="h-7 text-xs"
                          onClick={() => setDescription(tpl.text)}
                        >
                          {tpl.label}
                        </Button>
                      ))}
                    </div>
                    <Textarea
                      rows={5}
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="Describe your offerings, starting prices, target customers, and what questions the AI should ask..."
                    />
                  </CardContent>
                  <CardFooter className="justify-between">
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => setStep(1)}
                    >
                      <ArrowLeft className="mr-2 h-4 w-4" />
                      Back
                    </Button>
                    <div className="flex gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => setStep(3)}
                      >
                        Skip to WhatsApp
                      </Button>
                      <Button
                        type="submit"
                        disabled={extractMutation.isPending}
                      >
                        {extractMutation.isPending && (
                          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        )}
                        Extract Playbook with AI
                      </Button>
                    </div>
                  </CardFooter>
                </form>
              </Card>

              {extracted && (
                <Card className="border-primary/40">
                  <CardHeader>
                    <div className="flex items-center justify-between">
                      <CardTitle className="text-base flex items-center gap-2">
                        <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                        AI Extracted Configuration
                      </CardTitle>
                      <Badge variant="secondary">
                        Confidence {(extracted.confidence * 100).toFixed(0)}%
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="rounded-md bg-muted p-3 space-y-1">
                      <p className="font-semibold">
                        {
                          extracted.suggested_draft.company_profile
                            ?.business_name
                        }
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {extracted.suggested_draft.company_profile?.description}
                      </p>
                    </div>
                    {extracted.suggested_draft.services_and_pricing &&
                      extracted.suggested_draft.services_and_pricing.length >
                        0 && (
                        <div className="grid gap-2 sm:grid-cols-2">
                          {extracted.suggested_draft.services_and_pricing.map(
                            (svc, i) => (
                              <div
                                key={i}
                                className="rounded border p-2.5 text-xs space-y-1"
                              >
                                <div className="font-medium flex justify-between">
                                  <span>{svc.name}</span>
                                  {svc.starting_price != null && (
                                    <span>
                                      {svc.currency} {svc.starting_price}
                                    </span>
                                  )}
                                </div>
                                <p className="text-muted-foreground">
                                  {svc.description}
                                </p>
                              </div>
                            )
                          )}
                        </div>
                      )}
                  </CardContent>
                  <CardFooter className="justify-end">
                    <Button
                      onClick={handleApplyExtracted}
                      disabled={saveDraft.isPending}
                    >
                      {saveDraft.isPending && (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      )}
                      Apply &amp; Continue
                      <ArrowRight className="ml-2 h-4 w-4" />
                    </Button>
                  </CardFooter>
                </Card>
              )}
            </TabsContent>

            <TabsContent value="website" className="space-y-4">
              <Card>
                <CardHeader>
                  <CardTitle>Crawl Website &amp; Generate Markdown (.md)</CardTitle>
                  <CardDescription>
                    3-step processing: (1) crawls internal pages (services,
                    pricing, about, FAQs), (2) compiles a{" "}
                    <span className="font-mono">.md</span> knowledge file, and
                    (3) extracts structured Services, FAQs &amp; Policies into
                    your Playbook.
                  </CardDescription>
                </CardHeader>
                <form onSubmit={handleWebsiteImport} className="space-y-4">
                  <CardContent className="space-y-4 pt-4">
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div className="sm:col-span-2 space-y-1.5">
                        <Label>Website Root URL *</Label>
                        <Input
                          type="url"
                          value={websiteUrl}
                          onChange={(e) => setWebsiteUrl(e.target.value)}
                          placeholder="https://yourbusiness.com"
                          required
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Max Pages to Crawl</Label>
                        <Input
                          type="number"
                          min={1}
                          max={25}
                          value={maxPages}
                          onChange={(e) => setMaxPages(e.target.value)}
                        />
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <Label>Section Title (optional)</Label>
                      <Input
                        value={websiteTitle}
                        onChange={(e) => setWebsiteTitle(e.target.value)}
                        placeholder="Services & Pricing Knowledge"
                      />
                    </div>
                  </CardContent>
                  <CardFooter className="justify-between">
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => setStep(1)}
                    >
                      <ArrowLeft className="mr-2 h-4 w-4" />
                      Back
                    </Button>
                    <div className="flex gap-2">
                      <Button
                        type="submit"
                        disabled={
                          websiteMutation.isPending || saveDraft.isPending
                        }
                      >
                        {(websiteMutation.isPending || saveDraft.isPending) && (
                          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        )}
                        {websiteMutation.isPending
                          ? "Crawling & Populating Playbook..."
                          : "Crawl & Populate Playbook"}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => setStep(3)}
                      >
                        Next Step
                        <ArrowRight className="ml-2 h-4 w-4" />
                      </Button>
                    </div>
                  </CardFooter>
                </form>
              </Card>

              {crawledResult && (
                <Card className="border-primary/40">
                  <CardHeader>
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div>
                        <CardTitle className="text-base flex items-center gap-2">
                          <CheckCircle2 className="h-5 w-5 text-emerald-500" />
                          Website Crawled &amp; Markdown Saved
                        </CardTitle>
                        <CardDescription className="text-xs mt-1">
                          File:{" "}
                          <span className="font-mono">
                            {crawledResult.original_filename}
                          </span>{" "}
                          •{" "}
                          {String(
                            crawledResult.source_metadata?.pages_count ?? 1
                          )}{" "}
                          page(s) processed
                        </CardDescription>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() =>
                            void handleDownloadMarkdown(crawledResult)
                          }
                        >
                          <Download className="mr-1.5 h-3.5 w-3.5" />
                          Download .md
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          disabled={populateFromSource.isPending}
                          onClick={() => void handleExtractFromWebsiteMd()}
                        >
                          {populateFromSource.isPending && (
                            <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                          )}
                          <Sparkles className="mr-1.5 h-3.5 w-3.5" />
                          Re-sync Services &amp; FAQs
                        </Button>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4 pt-4">
                    {Boolean(crawledResult.source_metadata?.playbook_sync) && (() => {
                      const sync = crawledResult.source_metadata
                        .playbook_sync as {
                        status?: string;
                        services_added?: number;
                        total_services?: number;
                        policies_added?: number;
                        total_policies?: number;
                        company_profile_updated?: boolean;
                      };
                      return (
                        <div className="flex flex-wrap items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/5 px-3 py-2 text-xs">
                          <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
                          <span className="font-medium">Playbook Synced:</span>
                          <Badge variant="secondary">
                            +{sync.services_added ?? 0} Services ({sync.total_services ?? 0} total)
                          </Badge>
                          <Badge variant="secondary">
                            +{sync.policies_added ?? 0} FAQs &amp; Policies ({sync.total_policies ?? 0} total)
                          </Badge>
                          {sync.company_profile_updated && (
                            <Badge variant="outline">Company Profile Updated</Badge>
                          )}
                        </div>
                      );
                    })()}
                    {Array.isArray(
                      crawledResult.source_metadata?.pages_crawled
                    ) && (
                      <div className="space-y-1.5">
                        <Label className="text-xs">Discovered Pages</Label>
                        <div className="max-h-36 overflow-y-auto rounded-md border bg-muted/30 p-2.5 space-y-1">
                          {(
                            crawledResult.source_metadata
                              .pages_crawled as Array<{
                              url: string;
                              title: string;
                              chars: number;
                            }>
                          ).map((p) => (
                            <div
                              key={p.url}
                              className="flex items-center justify-between gap-2 text-xs"
                            >
                              <span className="truncate font-mono text-muted-foreground">
                                {p.url}
                              </span>
                              <Badge
                                variant="outline"
                                className="text-[10px] shrink-0"
                              >
                                {p.chars} chars
                              </Badge>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                    <div className="space-y-1.5">
                      <Label className="text-xs">
                        Generated Markdown Preview
                      </Label>
                      <Textarea
                        readOnly
                        rows={8}
                        className="font-mono text-xs"
                        value={crawledResult.extracted_content}
                      />
                    </div>
                  </CardContent>
                </Card>
              )}
            </TabsContent>

            <TabsContent value="docs" className="grid gap-4 lg:grid-cols-2 items-stretch">
              <Card className="flex flex-col">
                <CardHeader>
                  <CardTitle className="text-base">Upload Document</CardTitle>
                  <CardDescription>
                    PDF, DOCX, TXT, Markdown, or CSV pricing sheets.
                  </CardDescription>
                </CardHeader>
                <form
                  onSubmit={handleFileUpload}
                  className="flex-1 flex flex-col justify-between space-y-4"
                >
                  <CardContent>
                    <Input
                      type="file"
                      accept=".pdf,.docx,.txt,.md,.csv"
                      onChange={(e) =>
                        setSelectedFile(e.target.files?.[0] ?? null)
                      }
                    />
                  </CardContent>
                  <CardFooter className="justify-end">
                    <Button
                      type="submit"
                      disabled={fileMutation.isPending || saveDraft.isPending}
                    >
                      <Upload className="mr-2 h-4 w-4" />
                      Upload &amp; Append
                    </Button>
                  </CardFooter>
                </form>
              </Card>

              <Card className="flex flex-col">
                <CardHeader>
                  <CardTitle className="text-base">Paste Notes / FAQs</CardTitle>
                </CardHeader>
                <form
                  onSubmit={handleTextImport}
                  className="flex-1 flex flex-col justify-between space-y-4"
                >
                  <CardContent className="space-y-3">
                    <Input
                      value={rawTitle}
                      onChange={(e) => setRawTitle(e.target.value)}
                      placeholder="Title (e.g. Refund Policy)"
                      required
                    />
                    <Textarea
                      rows={3}
                      value={rawContent}
                      onChange={(e) => setRawContent(e.target.value)}
                      placeholder="Paste notes..."
                      required
                    />
                  </CardContent>
                  <CardFooter className="justify-between">
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => setStep(3)}
                    >
                      Continue to Step 3
                    </Button>
                    <Button
                      type="submit"
                      disabled={textMutation.isPending || saveDraft.isPending}
                    >
                      Append Notes
                    </Button>
                  </CardFooter>
                </form>
              </Card>
            </TabsContent>
          </Tabs>
        </div>
      )}

      {/* STEP 3: Connect WhatsApp Channel */}
      {step === 3 && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card className="flex flex-col justify-between">
            <div>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                    <path
                      fill="#0081FB"
                      d="M6.897 4C4.07 4 2 6.868 2 10.453c0 3.404 1.662 6.547 4.46 6.547 1.644 0 2.948-.98 4.472-3.48l1.07-1.766 1.07 1.766c1.524 2.5 2.828 3.48 4.472 3.48C20.338 17 22 13.857 22 10.453 22 6.868 19.93 4 17.103 4c-1.883 0-3.362 1.168-5.103 3.845C10.259 5.168 8.78 4 6.897 4Zm0 2.13c1.216 0 2.27.96 3.746 3.29l.17.272-.17.272C9.248 12.164 8.07 14.87 6.46 14.87c-1.45 0-2.33-2.063-2.33-4.417 0-2.444.97-4.323 2.767-4.323Zm10.206 0c1.797 0 2.767 1.879 2.767 4.323 0 2.354-.88 4.417-2.33 4.417-1.61 0-2.788-2.706-4.183-4.906l-.17-.272.17-.272c1.476-2.33 2.53-3.29 3.746-3.29Z"
                    />
                  </svg>
                  {metaStatus?.connected || (channels ?? []).length > 0
                    ? "WhatsApp Connected"
                    : "Connect WhatsApp"}
                </CardTitle>
                <CardDescription>
                  {metaStatus?.connected || (channels ?? []).length > 0
                    ? "Select your active number on the right, then continue."
                    : "Link your Meta WhatsApp Business account to get started."}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4 pt-4">
                {metaStatus?.connected || (channels ?? []).length > 0 ? (
                  <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-4 space-y-1">
                    <p className="text-sm font-medium flex items-center gap-1.5 text-emerald-500">
                      <CheckCircle2 className="h-4 w-4" />
                      Meta Account Linked
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Active number:{" "}
                      <span className="font-medium text-foreground">
                        {metaStatus?.display_phone_number ||
                          (channels ?? []).find((c) => c.status === "ACTIVE")
                            ?.display_phone_number ||
                          metaStatus?.phone_number_id ||
                          "Selected"}
                      </span>
                    </p>
                  </div>
                ) : (
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-lg border bg-muted/30 p-4">
                    <div className="space-y-0.5">
                      <p className="text-sm font-medium">Meta WhatsApp</p>
                      <p className="text-xs text-muted-foreground">
                        Connect your business numbers in one click.
                      </p>
                    </div>
                    <Button
                      type="button"
                      className="bg-[#0081FB] hover:bg-[#0070DC] bg-none text-white shrink-0"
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
                )}

                {!(metaStatus?.connected || (channels ?? []).length > 0) && (
                  <>
                    <div className="relative flex items-center py-1">
                      <div className="flex-grow border-t border-border" />
                      <span className="mx-3 text-xs uppercase tracking-wider text-muted-foreground">
                        or
                      </span>
                      <div className="flex-grow border-t border-border" />
                    </div>

                    <form onSubmit={handleRegisterChannel} className="space-y-3 rounded-lg border p-3.5">
                      <div className="space-y-1.5">
                        <Label className="text-xs">Phone Number ID *</Label>
                        <Input
                          value={phoneNumberId}
                          onChange={(e) => setPhoneNumberId(e.target.value)}
                          placeholder="e.g. 1372016022671262"
                          required
                        />
                      </div>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <div className="space-y-1.5">
                          <Label className="text-xs">WABA ID (optional)</Label>
                          <Input
                            value={wabaId}
                            onChange={(e) => setWabaId(e.target.value)}
                            placeholder="Business Account ID"
                          />
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-xs">Display Number</Label>
                          <Input
                            value={displayPhone}
                            onChange={(e) => setDisplayPhone(e.target.value)}
                            placeholder="+1 555-179-8304"
                          />
                        </div>
                      </div>
                      <div className="flex justify-end">
                        <Button
                          type="submit"
                          size="sm"
                          variant="secondary"
                          disabled={registerChannel.isPending}
                        >
                          {registerChannel.isPending && (
                            <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
                          )}
                          Add Number
                        </Button>
                      </div>
                    </form>
                  </>
                )}
              </CardContent>
            </div>
            <CardFooter className="justify-between border-t pt-4">
              <Button
                type="button"
                variant="ghost"
                onClick={() => setStep(2)}
              >
                <ArrowLeft className="mr-2 h-4 w-4" />
                Back
              </Button>
              <Button type="button" onClick={() => setStep(4)}>
                Continue
                <ArrowRight className="ml-2 h-4 w-4" />
              </Button>
            </CardFooter>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Your WhatsApp Numbers</CardTitle>
              <CardDescription>
                Pick the number for AI replies.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {(channels ?? []).length === 0 ? (
                <p className="text-sm text-muted-foreground py-6 text-center">
                  No numbers linked yet. You can still test the AI in Step 4.
                </p>
              ) : (
                (channels ?? []).map((ch) => {
                  const isActive = ch.status === "ACTIVE";
                  return (
                    <div
                      key={ch.id}
                      className={`flex items-center justify-between gap-3 rounded-lg border p-3 transition-colors ${
                        isActive
                          ? "border-emerald-500/40 bg-emerald-500/5"
                          : "hover:bg-muted/40"
                      }`}
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium truncate">
                          {ch.display_phone_number || ch.phone_number_id}
                        </p>
                        <p className="text-xs text-muted-foreground font-mono truncate">
                          {ch.phone_number_id}
                        </p>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {isActive ? (
                          <Badge className="bg-emerald-600/15 text-emerald-500 border-emerald-500/30">
                            <CheckCircle2 className="mr-1 h-3 w-3" />
                            ACTIVE
                          </Badge>
                        ) : (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={connectMetaChannel.isPending}
                            onClick={() =>
                              void connectMetaChannel.mutateAsync({
                                phone_number_id: ch.phone_number_id,
                                waba_id: ch.waba_id || undefined,
                                display_phone_number:
                                  ch.display_phone_number || undefined,
                                subscribe_webhook: true,
                              })
                            }
                          >
                            Use Number
                          </Button>
                        )}
                        <Button
                          type="button"
                          size="icon"
                          variant="ghost"
                          className="h-8 w-8 text-muted-foreground hover:text-destructive"
                          title="Remove number"
                          disabled={removeMetaChannel.isPending}
                          onClick={() =>
                            void removeMetaChannel.mutateAsync(
                              ch.phone_number_id
                            )
                          }
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </div>
                  );
                })
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* STEP 4: Test & Publish Live */}
      {step === 4 && (
        <div className="grid gap-6 xl:grid-cols-12">
          <div className="xl:col-span-5 space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Step 4: Review &amp; Go Live</CardTitle>
                <CardDescription>
                  Chat with your AI assistant on the right to verify its tone
                  and pricing before publishing.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                <div className="flex items-center justify-between rounded border p-3">
                  <span className="text-muted-foreground">Business Name</span>
                  <span className="font-medium">
                    {profile.business_name || "Not set"}
                  </span>
                </div>
                <div className="flex items-center justify-between rounded border p-3">
                  <span className="text-muted-foreground">
                    WhatsApp Channels
                  </span>
                  <Badge variant="secondary">
                    {channels?.length ?? 0} linked
                  </Badge>
                </div>
                <div className="flex items-center justify-between rounded border p-3">
                  <span className="text-muted-foreground">Playbook Status</span>
                  <Badge
                    variant={playbook?.active_version ? "default" : "outline"}
                  >
                    {playbook?.active_version
                      ? `Live v${playbook.active_version.version_number}`
                      : "Draft Only"}
                  </Badge>
                </div>
              </CardContent>
              <CardFooter className="flex justify-between gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => setStep(3)}
                >
                  <ArrowLeft className="mr-2 h-4 w-4" />
                  Back
                </Button>
                <Button
                  onClick={handleValidateAndPublish}
                  disabled={validateDraft.isPending || publishPlaybook.isPending}
                >
                  {(validateDraft.isPending || publishPlaybook.isPending) ? (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  ) : (
                    <ShieldCheck className="mr-2 h-4 w-4" />
                  )}
                  Validate &amp; Publish Live
                </Button>
              </CardFooter>
            </Card>
          </div>

          <div className="xl:col-span-7">
            <PreviewChatPanel />
          </div>
        </div>
      )}
    </div>
  );
}
