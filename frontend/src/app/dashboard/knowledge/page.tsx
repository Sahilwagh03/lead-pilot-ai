"use client";

import { useMemo, useRef, useState } from "react";
import {
  BookMarked,
  Download,
  FileText,
  Globe,
  Loader2,
  Pencil,
  Plus,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/context/auth-context";
import {
  downloadKnowledgeSourceMarkdown,
  useCreateKnowledgeEntry,
  useDeleteKnowledgeEntry,
  useDeleteKnowledgeSource,
  useImportKnowledgeFile,
  useImportKnowledgeText,
  useImportKnowledgeWebsite,
  useKnowledgeEntries,
  useKnowledgeSources,
  useUpdateKnowledgeEntry,
} from "@/hooks/use-knowledge";
import type { KnowledgeCategory, KnowledgeEntry } from "@/types/api";
import { formatRelativeTime } from "@/utils/formatters";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";

const KNOWLEDGE_CATEGORIES: KnowledgeCategory[] = [
  "BUSINESS_INFO",
  "SERVICES",
  "PRICING",
  "FAQ",
  "PROCESS",
  "POLICIES",
  "CONTACT",
  "OTHER",
];

export default function KnowledgeBasePage() {
  const { activeOrgId } = useAuth();
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<string>("ALL");

  const { data: entries, isLoading: loadingEntries } = useKnowledgeEntries({
    category: categoryFilter === "ALL" ? undefined : categoryFilter,
    search: search.trim() || undefined,
  });
  const { data: sources, isLoading: loadingSources } = useKnowledgeSources();

  const createEntry = useCreateKnowledgeEntry();
  const updateEntry = useUpdateKnowledgeEntry();
  const deleteEntry = useDeleteKnowledgeEntry();
  const importText = useImportKnowledgeText();
  const importWebsite = useImportKnowledgeWebsite();
  const importFile = useImportKnowledgeFile();
  const deleteSource = useDeleteKnowledgeSource();

  // Entry create/edit dialog
  const [entryDialogOpen, setEntryDialogOpen] = useState(false);
  const [editingEntry, setEditingEntry] = useState<KnowledgeEntry | null>(null);
  const [formCategory, setFormCategory] =
    useState<KnowledgeCategory>("BUSINESS_INFO");
  const [formTitle, setFormTitle] = useState("");
  const [formQuestion, setFormQuestion] = useState("");
  const [formAnswer, setFormAnswer] = useState("");
  const [formContent, setFormContent] = useState("");
  const [formLanguage, setFormLanguage] = useState("en");
  const [formIsActive, setFormIsActive] = useState(true);

  // Import dialogs
  const [textDialogOpen, setTextDialogOpen] = useState(false);
  const [textTitle, setTextTitle] = useState("");
  const [textContent, setTextContent] = useState("");

  const [websiteDialogOpen, setWebsiteDialogOpen] = useState(false);
  const [websiteTitle, setWebsiteTitle] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [autoPopulatePlaybook, setAutoPopulatePlaybook] = useState(true);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const stats = useMemo(() => {
    const list = entries ?? [];
    return {
      total: list.length,
      active: list.filter((e) => e.is_active).length,
      sources: sources?.length ?? 0,
    };
  }, [entries, sources]);

  const openCreateDialog = () => {
    setEditingEntry(null);
    setFormCategory("BUSINESS_INFO");
    setFormTitle("");
    setFormQuestion("");
    setFormAnswer("");
    setFormContent("");
    setFormLanguage("en");
    setFormIsActive(true);
    setEntryDialogOpen(true);
  };

  const openEditDialog = (entry: KnowledgeEntry) => {
    setEditingEntry(entry);
    setFormCategory(entry.category);
    setFormTitle(entry.title);
    setFormQuestion(entry.question ?? "");
    setFormAnswer(entry.answer ?? "");
    setFormContent(entry.content);
    setFormLanguage(entry.language || "en");
    setFormIsActive(entry.is_active);
    setEntryDialogOpen(true);
  };

  const handleSaveEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formTitle.trim() || !formContent.trim()) return;

    if (editingEntry) {
      await updateEntry.mutateAsync({
        id: editingEntry.id,
        payload: {
          category: formCategory,
          title: formTitle.trim(),
          question: formQuestion.trim() || null,
          answer: formAnswer.trim() || null,
          content: formContent.trim(),
          language: formLanguage.trim() || "en",
          is_active: formIsActive,
        },
      });
    } else {
      await createEntry.mutateAsync({
        category: formCategory,
        title: formTitle.trim(),
        question: formQuestion.trim() || null,
        answer: formAnswer.trim() || null,
        content: formContent.trim(),
        language: formLanguage.trim() || "en",
        is_active: formIsActive,
      });
    }
    setEntryDialogOpen(false);
  };

  const handleToggleActive = async (entry: KnowledgeEntry) => {
    await updateEntry.mutateAsync({
      id: entry.id,
      payload: { is_active: !entry.is_active },
    });
  };

  const handleDeleteEntry = async (entry: KnowledgeEntry) => {
    await deleteEntry.mutateAsync(entry.id);
  };

  const handleImportText = async (e: React.FormEvent) => {
    e.preventDefault();
    await importText.mutateAsync({
      title: textTitle.trim(),
      content: textContent.trim(),
    });
    setTextTitle("");
    setTextContent("");
    setTextDialogOpen(false);
  };

  const handleImportWebsite = async (e: React.FormEvent) => {
    e.preventDefault();
    await importWebsite.mutateAsync({
      title: websiteTitle.trim() || undefined,
      url: websiteUrl.trim(),
      auto_populate_playbook: autoPopulatePlaybook,
    });
    setWebsiteTitle("");
    setWebsiteUrl("");
    setWebsiteDialogOpen(false);
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    await importFile.mutateAsync(file);
    e.target.value = "";
  };

  const handleDownloadMarkdown = async (
    sourceId: string,
    filename?: string | null
  ) => {
    try {
      await downloadKnowledgeSourceMarkdown(
        sourceId,
        activeOrgId,
        filename || "knowledge.md"
      );
    } catch {
      toast.error("Failed to download markdown");
    }
  };

  const handleDeleteSource = async (sourceId: string) => {
    if (!confirm("Delete this knowledge source? Content already added to your playbook stays until you edit it.")) return;
    await deleteSource.mutateAsync(sourceId);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Knowledge Base
          </h1>
          <p className="text-sm text-muted-foreground">
            Manage structured AI grounding entries, documents, and crawled
            website knowledge.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => setTextDialogOpen(true)}>
            <FileText className="mr-2 h-4 w-4" />
            Import Text
          </Button>
          <Button variant="outline" onClick={() => setWebsiteDialogOpen(true)}>
            <Globe className="mr-2 h-4 w-4" />
            Crawl Website
          </Button>
          <Button
            variant="outline"
            disabled={importFile.isPending}
            onClick={() => fileInputRef.current?.click()}
          >
            {importFile.isPending ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <Upload className="mr-2 h-4 w-4" />
            )}
            Upload Doc
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt,.md"
            className="hidden"
            onChange={handleFileChange}
          />
          <Button onClick={openCreateDialog}>
            <Plus className="mr-2 h-4 w-4" />
            Add Entry
          </Button>
        </div>
      </div>

      {/* Summary cards */}
      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Entries</CardDescription>
            <CardTitle className="text-2xl">{stats.total}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Active Grounding Entries</CardDescription>
            <CardTitle className="text-2xl">{stats.active}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Imported Sources</CardDescription>
            <CardTitle className="text-2xl">{stats.sources}</CardTitle>
          </CardHeader>
        </Card>
      </div>

      <Tabs defaultValue="entries" className="space-y-4">
        <TabsList>
          <TabsTrigger value="entries">Knowledge Entries</TabsTrigger>
          <TabsTrigger value="sources">Imported Sources</TabsTrigger>
        </TabsList>

        <TabsContent value="entries" className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="relative w-full max-w-sm">
                  <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                  <Input
                    placeholder="Search title, question, or content..."
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    className="pl-8"
                  />
                </div>
                <Select
                  value={categoryFilter}
                  onValueChange={(v) => setCategoryFilter(v ?? "ALL")}
                >
                  <SelectTrigger className="w-[190px]">
                    <SelectValue placeholder="All categories" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="ALL">All Categories</SelectItem>
                    {KNOWLEDGE_CATEGORIES.map((cat) => (
                      <SelectItem key={cat} value={cat}>
                        {cat.replace("_", " ")}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </CardHeader>
            <CardContent>
              {loadingEntries ? (
                <div className="space-y-2">
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-full" />
                </div>
              ) : !entries || entries.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-12 text-center">
                  <BookMarked className="mb-3 h-10 w-10 text-muted-foreground/60" />
                  <p className="text-sm font-medium">No knowledge entries yet</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Add FAQs, pricing, or service details so the AI replies
                    accurately.
                  </p>
                  <Button
                    size="sm"
                    className="mt-4"
                    onClick={openCreateDialog}
                  >
                    <Plus className="mr-1.5 h-4 w-4" />
                    Create First Entry
                  </Button>
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Title</TableHead>
                      <TableHead>Category</TableHead>
                      <TableHead>Language</TableHead>
                      <TableHead>Active</TableHead>
                      <TableHead>Updated</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {entries.map((entry) => (
                      <TableRow key={entry.id}>
                        <TableCell className="max-w-md">
                          <div className="font-medium">{entry.title}</div>
                          <div className="line-clamp-1 text-xs text-muted-foreground">
                            {entry.question || entry.content}
                          </div>
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {entry.category.replace("_", " ")}
                          </Badge>
                        </TableCell>
                        <TableCell className="uppercase text-xs text-muted-foreground">
                          {entry.language}
                        </TableCell>
                        <TableCell>
                          <Switch
                            checked={entry.is_active}
                            onCheckedChange={() => handleToggleActive(entry)}
                          />
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {formatRelativeTime(entry.updated_at)}
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              size="icon"
                              variant="ghost"
                              onClick={() => openEditDialog(entry)}
                              title="Edit"
                            >
                              <Pencil className="h-4 w-4" />
                            </Button>
                            <Button
                              size="icon"
                              variant="ghost"
                              className="text-destructive hover:text-destructive"
                              onClick={() => handleDeleteEntry(entry)}
                              title="Delete"
                            >
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="sources" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Imported Sources</CardTitle>
              <CardDescription>
                Websites, PDFs, DOCX, and raw text imported for this
                organization.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {loadingSources ? (
                <div className="space-y-2">
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-full" />
                </div>
              ) : !sources || sources.length === 0 ? (
                <div className="py-10 text-center text-sm text-muted-foreground">
                  No imported sources yet. Use Import Text, Crawl Website, or
                  Upload Doc above.
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Title</TableHead>
                      <TableHead>Type</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Imported</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sources.map((src) => (
                      <TableRow key={src.id}>
                        <TableCell className="max-w-md">
                          <div className="font-medium">{src.title}</div>
                          {src.source_url && (
                            <div className="truncate text-xs text-muted-foreground">
                              {src.source_url}
                            </div>
                          )}
                        </TableCell>
                        <TableCell>
                          <Badge variant="outline">{src.source_type}</Badge>
                        </TableCell>
                        <TableCell>
                          <div className="space-y-0.5">
                            <Badge variant={src.extraction_status === "FAILED" ? "destructive" : "secondary"}>
                              {src.extraction_status}
                            </Badge>
                            {src.extraction_status === "FAILED" && (src.source_metadata as Record<string, string>)?.failure_reason && (
                              <p className="text-xs text-destructive max-w-xs">
                                {(src.source_metadata as Record<string, string>).failure_reason}
                              </p>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {formatRelativeTime(src.created_at)}
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() =>
                                handleDownloadMarkdown(
                                  src.id,
                                  src.original_filename || src.title
                                )
                              }
                            >
                              <Download className="mr-1.5 h-3.5 w-3.5" />
                              .md
                            </Button>
                            <Button
                              size="icon"
                              variant="ghost"
                              className="text-destructive hover:text-destructive"
                              onClick={() => handleDeleteSource(src.id)}
                              disabled={deleteSource.isPending}
                              title="Delete source"
                            >
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {/* Create / Edit Knowledge Entry Dialog */}
      <Dialog open={entryDialogOpen} onOpenChange={setEntryDialogOpen}>
        <DialogContent className="flex max-h-[90vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl">
          <DialogHeader className="shrink-0 border-b px-6 py-4">
            <DialogTitle>
              {editingEntry ? "Edit Knowledge Entry" : "Add Knowledge Entry"}
            </DialogTitle>
            <DialogDescription>
              Provide clear business facts, FAQs, or pricing rules for AI
              grounding.
            </DialogDescription>
          </DialogHeader>
          <form
            onSubmit={handleSaveEntry}
            className="flex min-h-0 flex-1 flex-col"
          >
            <div className="flex-1 space-y-3 overflow-y-auto px-6 py-4">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label>Category</Label>
                <Select
                  value={formCategory}
                  onValueChange={(v) =>
                    setFormCategory(v as KnowledgeCategory)
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {KNOWLEDGE_CATEGORIES.map((cat) => (
                      <SelectItem key={cat} value={cat}>
                        {cat.replace("_", " ")}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="kb-lang">Language</Label>
                <Input
                  id="kb-lang"
                  value={formLanguage}
                  onChange={(e) => setFormLanguage(e.target.value)}
                  placeholder="en"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="kb-title">Title</Label>
              <Input
                id="kb-title"
                required
                value={formTitle}
                onChange={(e) => setFormTitle(e.target.value)}
                placeholder="e.g. Standard Onboarding Pricing"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="kb-question">Sample Question (optional)</Label>
              <Input
                id="kb-question"
                value={formQuestion}
                onChange={(e) => setFormQuestion(e.target.value)}
                placeholder="e.g. How much does your monthly plan cost?"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="kb-answer">Direct Answer (optional)</Label>
                <Textarea
                  id="kb-answer"
                  rows={3}
                  value={formAnswer}
                  onChange={(e) => setFormAnswer(e.target.value)}
                  placeholder="Concise answer if this is an FAQ..."
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="kb-content">Detailed Content</Label>
                <Textarea
                  id="kb-content"
                  required
                  rows={3}
                  value={formContent}
                  onChange={(e) => setFormContent(e.target.value)}
                  placeholder="Full policy, pricing breakdown, or service description..."
                />
              </div>
            </div>

            <div className="flex items-center justify-between rounded-md border p-3">
              <div>
                <Label htmlFor="kb-active">Active in AI Grounding</Label>
                <p className="text-xs text-muted-foreground">
                  Inactive entries are excluded from AI context.
                </p>
              </div>
              <Switch
                id="kb-active"
                checked={formIsActive}
                onCheckedChange={setFormIsActive}
              />
            </div>
            </div>

            <DialogFooter className="mx-0 mb-0 shrink-0 border-t px-6 py-4">
              <Button
                type="button"
                variant="outline"
                onClick={() => setEntryDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={createEntry.isPending || updateEntry.isPending}
              >
                {(createEntry.isPending || updateEntry.isPending) && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                {editingEntry ? "Save Changes" : "Create Entry"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Import Text Dialog */}
      <Dialog open={textDialogOpen} onOpenChange={setTextDialogOpen}>
        <DialogContent className="sm:max-w-lg max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Import Raw Text / Markdown</DialogTitle>
            <DialogDescription>
              Paste notes, SOPs, or product docs into your organization&apos;s
              knowledge library.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleImportText} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="txt-title">Title</Label>
              <Input
                id="txt-title"
                required
                minLength={2}
                value={textTitle}
                onChange={(e) => setTextTitle(e.target.value)}
                placeholder="e.g. Q4 Pricing Sheet"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="txt-content">Content</Label>
              <Textarea
                id="txt-content"
                required
                minLength={10}
                rows={6}
                value={textContent}
                onChange={(e) => setTextContent(e.target.value)}
                placeholder="Paste markdown or plain text..."
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setTextDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={importText.isPending}>
                {importText.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                Import Text
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Crawl Website Dialog */}
      <Dialog open={websiteDialogOpen} onOpenChange={setWebsiteDialogOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Crawl Website</DialogTitle>
            <DialogDescription>
              Extract pages from a public website into Markdown and optionally
              populate your Business Playbook.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleImportWebsite} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="web-url">Website URL</Label>
              <Input
                id="web-url"
                type="url"
                required
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                placeholder="https://example.com"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="web-title">Title (optional)</Label>
              <Input
                id="web-title"
                value={websiteTitle}
                onChange={(e) => setWebsiteTitle(e.target.value)}
                placeholder="Company Website"
              />
            </div>
            <div className="flex items-center justify-between rounded-md border p-3">
              <div>
                <Label htmlFor="web-playbook">Auto-populate Playbook</Label>
                <p className="text-xs text-muted-foreground">
                  Extract services, FAQs, and policies into draft playbook.
                </p>
              </div>
              <Switch
                id="web-playbook"
                checked={autoPopulatePlaybook}
                onCheckedChange={setAutoPopulatePlaybook}
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setWebsiteDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={importWebsite.isPending}>
                {importWebsite.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                Crawl & Import
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
