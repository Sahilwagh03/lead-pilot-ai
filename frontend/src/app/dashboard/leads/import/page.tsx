"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import {
  AlertTriangle, ArrowLeft, CheckCircle2, RotateCcw, ClipboardPaste, FileSpreadsheet, Link2, Loader2, Megaphone, Sparkles, Upload,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  type ImportTarget, type MappingColumn, useImportRows, useLeadImport, useRunImport, useSaveImportMapping, useStartBroadcast, useStartImport,
} from "@/hooks/use-messaging";
import { apiClient } from "@/lib/axios";
import { cn } from "@/lib/utils";

const TARGETS: Record<ImportTarget, string> = {
  whatsapp_phone: "WhatsApp number",
  name: "Full name",
  first_name: "First name",
  last_name: "Last name",
  email: "Email",
  tag: "Tag / segment",
  custom_field: "Keep as custom field",
  ignore: "Don't import",
};

export default function ImportLeadsPage() {
  return (
    <Suspense>
      <ImportLeads />
    </Suspense>
  );
}

function ImportLeads() {
  const router = useRouter();
  const { start: startBroadcast, isPending: startingBroadcast } = useStartBroadcast();
  // The current import lives in the URL, not component state. With cacheComponents the
  // page stays mounted between visits, so state would keep showing the last import and
  // you could never start a new one. /dashboard/leads/import (no id) is always a fresh form.
  const importId = useSearchParams().get("id");
  const setImportId = (id: string | null) =>
    router.replace(id ? `/dashboard/leads/import?id=${id}` : "/dashboard/leads/import");
  const { data: imp } = useLeadImport(importId);
  const start = useStartImport();
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [dragging, setDragging] = useState(false);

  const begin = (v: Parameters<typeof start.mutate>[0]) =>
    start.mutate(v, {
      onSuccess: (i) => {
        setUrl("");
        setText("");
        setImportId(i.id);
      },
    });

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="icon" asChild><Link href="/dashboard/leads"><ArrowLeft className="size-4" /></Link></Button>
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Import leads</h1>
          <p className="text-sm text-muted-foreground">
            Upload an Excel or CSV file, paste a Google Sheet link, or paste a list. AI works out the columns for you.
          </p>
        </div>
      </div>

      {!imp && (
        <Card>
          <CardContent>
            <Tabs defaultValue="file">
              <TabsList>
                <TabsTrigger value="file" className="gap-2"><FileSpreadsheet className="size-4" />File</TabsTrigger>
                <TabsTrigger value="url" className="gap-2"><Link2 className="size-4" />Link</TabsTrigger>
                <TabsTrigger value="text" className="gap-2"><ClipboardPaste className="size-4" />Paste</TabsTrigger>
              </TabsList>
              <TabsContent value="file" className="pt-4">
                <label
                  onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(e) => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files[0]; if (f) begin({ kind: "file", file: f }); }}
                  className={cn("flex cursor-pointer flex-col items-center gap-3 rounded-xl border-2 border-dashed p-10 text-center transition-colors",
                    dragging ? "border-primary bg-primary/5" : "hover:bg-muted/50")}>
                  {start.isPending ? <Loader2 className="size-8 animate-spin text-primary" /> : <Upload className="size-8 text-muted-foreground" />}
                  <div>
                    <p className="font-medium">Drop a file here or click to choose</p>
                    <p className="text-xs text-muted-foreground">.xlsx, .csv, .docx, .pdf or .txt, up to 10 MB and 10,000 rows</p>
                  </div>
                  <input type="file" hidden accept=".xlsx,.csv,.tsv,.docx,.pdf,.txt"
                    onChange={(e) => { const f = e.target.files?.[0]; if (f) begin({ kind: "file", file: f }); }} />
                </label>
              </TabsContent>
              <TabsContent value="url" className="space-y-3 pt-4">
                <Input placeholder="https://docs.google.com/spreadsheets/d/…" value={url} onChange={(e) => setUrl(e.target.value)} />
                <p className="text-xs text-muted-foreground">Google Sheets, Google Docs, Google Drive, Dropbox or any direct file link. The link must be shared as &quot;Anyone with the link can view&quot;.</p>
                <Button disabled={url.length < 8 || start.isPending} onClick={() => begin({ kind: "url", url })}>
                  {start.isPending && <Loader2 className="size-4 animate-spin" />} Fetch list
                </Button>
              </TabsContent>
              <TabsContent value="text" className="space-y-3 pt-4">
                <Textarea rows={8} placeholder={"Rahul Sharma - 98765 43210 - Pune\nPriya, +91 91234 56789, loves biryani"} value={text} onChange={(e) => setText(e.target.value)} />
                <Button disabled={text.trim().length < 5 || start.isPending} onClick={() => begin({ kind: "text", text })}>
                  {start.isPending && <Loader2 className="size-4 animate-spin" />} Read contacts
                </Button>
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
      )}

      {imp?.status === "PARSING" && (
        <Card><CardContent className="flex items-center gap-3 py-10">
          <Sparkles className="size-5 animate-pulse text-primary" />
          <div><p className="font-medium">Reading your list…</p><p className="text-sm text-muted-foreground">AI is matching columns to lead fields.</p></div>
        </CardContent></Card>
      )}

      {imp?.status === "FAILED" && (
        <Card className="border-destructive/40"><CardContent className="space-y-3 py-6">
          <p className="flex items-center gap-2 font-medium text-destructive"><AlertTriangle className="size-4" />{imp.error ?? "Import failed"}</p>
          <Button variant="outline" onClick={() => setImportId(null)}>Try another file</Button>
        </CardContent></Card>
      )}

      {imp && (imp.status === "NEEDS_MAPPING" || imp.status === "READY") && (
        <>
          <MappingStep key={imp.id} importId={imp.id} />
          <Button variant="ghost" size="sm" onClick={() => setImportId(null)}>
            <RotateCcw className="size-4" />Start over with a different list
          </Button>
        </>
      )}

      {imp?.status === "IMPORTING" && (
        <Card><CardContent className="flex items-center gap-3 py-10">
          <Loader2 className="size-5 animate-spin text-primary" />
          <p>Importing… {imp.created_count + imp.updated_count} of {imp.valid_rows + imp.existing_rows} done</p>
        </CardContent></Card>
      )}

      {imp?.status === "COMPLETED" && (
        <Card><CardContent className="space-y-4 py-8 text-center">
          <CheckCircle2 className="mx-auto size-10 text-emerald-500" />
          <div>
            <p className="text-lg font-semibold">
              {imp.created_count} new {imp.created_count === 1 ? "lead" : "leads"} added, {imp.updated_count} updated
            </p>
            <p className="text-sm text-muted-foreground">
              Saved as the list <span className="font-medium text-foreground">“{imp.name ?? imp.file_name}”</span>. Pick it by name when you send a broadcast.
            </p>
          </div>
          <div className="flex justify-center gap-2">
            <Button onClick={() => startBroadcast(imp.id, imp.name)} disabled={startingBroadcast}>
              {startingBroadcast ? <Loader2 className="size-4 animate-spin" /> : <Megaphone className="size-4" />}Send a campaign to this list
            </Button>
            <Button variant="outline" onClick={() => setImportId(null)}>
              <Upload className="size-4" />Import another list
            </Button>
            <Button variant="ghost" onClick={() => router.push("/dashboard/leads")}>View leads</Button>
          </div>
        </CardContent></Card>
      )}
    </div>
  );
}

/** Pre-fill the list name from the file name ("Diwali Customers.xlsx" → "Diwali Customers"). */
function suggestListName(fileName: string | null | undefined): string {
  if (!fileName || fileName === "Pasted list" || fileName === "upload") return "";
  return fileName.replace(/\.[a-z0-9]{2,5}$/i, "").replace(/[_-]+/g, " ").trim().slice(0, 120);
}

function MappingStep({ importId }: { importId: string }) {
  const { data: imp } = useLeadImport(importId);
  const { data: rows } = useImportRows(importId, "ALL");
  const save = useSaveImportMapping();
  const run = useRunImport();
  const [cols, setCols] = useState<MappingColumn[]>(imp?.column_mapping ?? []);
  const [country, setCountry] = useState(imp?.default_country_code ?? "91");
  const [dirty, setDirty] = useState(imp?.status !== "READY");
  const [problem, setProblem] = useState<string | null>(null);
  const [consent, setConsent] = useState(false);
  const [tags, setTags] = useState("");
  const [listName, setListName] = useState(() => suggestListName(imp?.file_name));
  const [policy, setPolicy] = useState("UPDATE_EMPTY_FIELDS");
  const { data: problemRows } = useImportRows(problem ? importId : null, problem);
  if (!imp) return null;
  const toImport = imp.valid_rows + (policy === "SKIP" ? 0 : imp.existing_rows);

  const sample = (rows?.items ?? []).slice(0, 3);
  const update = (i: number, patch: Partial<MappingColumn>) => {
    setCols(cols.map((c) => (c.column_index === i ? { ...c, ...patch } : c)));
    setDirty(true);
  };
  const phoneCols = cols.filter((c) => c.target === "whatsapp_phone").length;

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Sparkles className="size-4 text-primary" /> Check the columns
            {imp.ai_suggestions?.used_ai === false && <Badge variant="secondary">matched by rules</Badge>}
          </CardTitle>
          <CardDescription>{imp.file_name} · {imp.total_rows} rows</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {(imp.ai_suggestions?.notes ?? []).length > 0 && (
            <ul className="space-y-1 rounded-lg bg-primary/5 p-3 text-sm">
              {imp.ai_suggestions!.notes!.map((n, i) => <li key={i}>• {n}</li>)}
            </ul>
          )}
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Column</TableHead>
                  <TableHead>Example values</TableHead>
                  <TableHead className="w-56">Import as</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {imp.headers.map((h, i) => {
                  const c = cols.find((x) => x.column_index === i) ?? { column_index: i, target: "ignore" as ImportTarget };
                  return (
                    <TableRow key={i} className={c.target === "ignore" ? "opacity-60" : ""}>
                      <TableCell className="font-medium">{h}</TableCell>
                      <TableCell className="max-w-64 truncate text-xs text-muted-foreground">
                        {sample.map((r) => r.raw[i]).filter(Boolean).join(" · ")}
                      </TableCell>
                      <TableCell className="space-y-2">
                        <Select value={c.target} onValueChange={(v) => {
                          const t = v as ImportTarget;
                          if (!cols.find((x) => x.column_index === i)) setCols([...cols, { column_index: i, target: t }]);
                          update(i, t === "custom_field"
                            ? { target: t, custom_key: c.custom_key || h.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || `field_${i}`, custom_label: c.custom_label || h, field_type: c.field_type || "TEXT" }
                            : { target: t });
                        }}>
                          <SelectTrigger><SelectValue /></SelectTrigger>
                          <SelectContent>{Object.entries(TARGETS).map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent>
                        </Select>
                        {c.target === "custom_field" && (
                          <div className="flex gap-1">
                            <Input className="h-8 text-xs" value={c.custom_label ?? ""} onChange={(e) => update(i, { custom_label: e.target.value })} />
                            <Select value={c.field_type ?? "TEXT"} onValueChange={(v) => update(i, { field_type: v as MappingColumn["field_type"] })}>
                              <SelectTrigger className="h-8 w-24 text-xs"><SelectValue /></SelectTrigger>
                              <SelectContent>{["TEXT", "NUMBER", "DATE", "BOOLEAN"].map((t) => <SelectItem key={t} value={t}>{t.toLowerCase()}</SelectItem>)}</SelectContent>
                            </Select>
                          </div>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-1">
              <Label className="text-xs">Country code for numbers without one</Label>
              <Input className="w-28" value={country} onChange={(e) => { setCountry(e.target.value.replace(/\D/g, "")); setDirty(true); }} />
            </div>
            <Button disabled={phoneCols !== 1 || save.isPending}
              onClick={() => save.mutate({ id: importId, columns: cols, default_country_code: country || "91" }, { onSuccess: () => setDirty(false) })}>
              {save.isPending && <Loader2 className="size-4 animate-spin" />} Check rows
            </Button>
            {phoneCols !== 1 && <span className="text-sm text-destructive">Choose exactly one WhatsApp number column.</span>}
          </div>
        </CardContent>
      </Card>

      {imp.status === "READY" && !dirty && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Ready to import</CardTitle>
            <CardDescription>Click a number to see those rows.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-4">
              {[
                ["VALID", "New leads", imp.valid_rows, "text-emerald-600"],
                ["EXISTING_LEAD", "Already in LeadFlow", imp.existing_rows, "text-sky-600"],
                ["DUPLICATE_IN_FILE", "Repeated in file", imp.duplicate_rows, "text-muted-foreground"],
                ["INVALID", "Need fixing", imp.invalid_rows, "text-destructive"],
              ].map(([key, label, n, cls]) => (
                <button key={key as string} type="button" onClick={() => setProblem(problem === key ? null : (key as string))}
                  className={cn("rounded-lg border p-3 text-left hover:bg-muted", problem === key && "ring-2 ring-primary/30")}>
                  <p className={cn("text-2xl font-bold", cls as string)}>{n as number}</p>
                  <p className="text-xs text-muted-foreground">{label as string}</p>
                </button>
              ))}
            </div>
            {problem && (
              <div className="max-h-64 overflow-auto rounded-lg border">
                <Table>
                  <TableBody>
                    {(problemRows?.items ?? []).map((r) => (
                      <TableRow key={r.row_number}>
                        <TableCell className="w-12 text-xs text-muted-foreground">#{r.row_number}</TableCell>
                        <TableCell className="text-xs">{r.normalized?.name ?? r.raw.slice(0, 3).join(" · ")}</TableCell>
                        <TableCell className="text-xs">{r.normalized?.whatsapp_phone ? `+${r.normalized.whatsapp_phone}` : "—"}</TableCell>
                        <TableCell className="text-xs text-destructive">{r.errors?.join("; ")}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            {imp.invalid_rows > 0 && (
              <Button variant="link" className="h-auto p-0 text-xs" onClick={async () => {
                const res = await apiClient.get(`/leads/imports/${importId}/rows`, { params: { status: "INVALID", format: "csv" }, responseType: "blob" });
                const a = document.createElement("a");
                a.href = URL.createObjectURL(res.data);
                a.download = "rows-to-fix.csv";
                a.click();
              }}>Download rows to fix (CSV)</Button>
            )}
            <div className="space-y-1">
              <Label htmlFor="list-name">List name</Label>
              <Input id="list-name" maxLength={120} placeholder="e.g. Diwali customers 2026"
                value={listName} onChange={(e) => setListName(e.target.value)} />
              <p className="text-xs text-muted-foreground">You&apos;ll pick this list by name when sending a broadcast.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1">
                <Label className="text-xs">Add tags (optional, comma separated)</Label>
                <Input placeholder="VIP, Pune" value={tags} onChange={(e) => setTags(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">For people already in LeadFlow</Label>
                <Select value={policy} onValueChange={setPolicy}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="UPDATE_EMPTY_FIELDS">Fill in missing details only</SelectItem>
                    <SelectItem value="OVERWRITE">Replace with file values</SelectItem>
                    <SelectItem value="SKIP">Leave them unchanged</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <label className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-sm">
              <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <span>These customers agreed to receive WhatsApp messages from my business (for example at billing, on a form, or by messaging us). <span className="text-muted-foreground">WhatsApp can block numbers that message people without permission.</span></span>
            </label>
            <Button size="lg" disabled={!consent || !listName.trim() || run.isPending || imp.valid_rows + imp.existing_rows === 0}
              onClick={() => run.mutate({ id: importId, name: listName.trim(), consent_confirmed: true, tags: tags.split(",").map((t) => t.trim()).filter(Boolean), duplicate_policy: policy })}>
              {run.isPending && <Loader2 className="size-4 animate-spin" />}
              Import {toImport} {toImport === 1 ? "lead" : "leads"}
            </Button>
          </CardContent>
        </Card>
      )}
    </>
  );
}
