"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  ExternalLink,
  Megaphone,
  MessageSquare,
  RefreshCw,
  Search,
} from "lucide-react";
import { useCampaignAttributions } from "@/hooks/use-campaigns";
import { useLeads } from "@/hooks/use-leads";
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
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function CampaignsPage() {
  const {
    data: attributions,
    isLoading,
    isFetching,
    refetch,
  } = useCampaignAttributions(100, 0);
  const { data: leads } = useLeads({ limit: 100 });

  const [search, setSearch] = useState("");
  const [sourceTypeFilter, setSourceTypeFilter] = useState<string>("ALL");

  const leadMap = useMemo(() => {
    const map = new Map<string, { name: string; phone: string }>();
    for (const l of leads ?? []) {
      const contact =
        l.whatsapp_phone ||
        (l.instagram_username ? `@${l.instagram_username}` : "Lead");
      map.set(l.id, {
        name: l.name || contact,
        phone: contact,
      });
    }
    return map;
  }, [leads]);

  const sourceTypes = useMemo(() => {
    const set = new Set<string>();
    for (const a of attributions ?? []) {
      if (a.source_type) set.add(a.source_type);
    }
    return Array.from(set).sort();
  }, [attributions]);

  const filtered = useMemo(() => {
    const list = attributions ?? [];
    const q = search.trim().toLowerCase();
    return list.filter((a) => {
      if (sourceTypeFilter !== "ALL" && a.source_type !== sourceTypeFilter) {
        return false;
      }
      if (!q) return true;
      const lead = leadMap.get(a.lead_id);
      return (
        (a.source_id ?? "").toLowerCase().includes(q) ||
        (a.ctwa_clid ?? "").toLowerCase().includes(q) ||
        (a.source_url ?? "").toLowerCase().includes(q) ||
        (lead?.name ?? "").toLowerCase().includes(q) ||
        (lead?.phone ?? "").toLowerCase().includes(q)
      );
    });
  }, [attributions, sourceTypeFilter, search, leadMap]);

  const stats = useMemo(() => {
    const list = attributions ?? [];
    const uniqueSources = new Set(
      list.map((a) => a.source_id).filter(Boolean)
    );
    const withClid = list.filter((a) => Boolean(a.ctwa_clid)).length;
    const within72h = list.filter((a) => {
      const seen = new Date(a.first_seen_at).getTime();
      return Date.now() - seen <= 72 * 60 * 60 * 1000;
    }).length;
    return {
      total: list.length,
      uniqueSources: uniqueSources.size,
      withClid,
      within72h,
    };
  }, [attributions]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Campaigns & CTWA Attribution
          </h1>
          <p className="text-sm text-muted-foreground">
            Track leads originating from Meta Click-to-WhatsApp Ads and referral
            links.
          </p>
        </div>
        <Button
          variant="outline"
          disabled={isFetching}
          onClick={() => refetch()}
        >
          <RefreshCw
            className={`mr-2 h-4 w-4 ${isFetching ? "animate-spin" : ""}`}
          />
          Refresh
        </Button>
      </div>

      {/* KPIs */}
      <div className="grid gap-4 sm:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Attributed Leads</CardDescription>
            <CardTitle className="text-2xl">{stats.total}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Unique Campaigns / Ads</CardDescription>
            <CardTitle className="text-2xl">{stats.uniqueSources}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>CTWA Click IDs</CardDescription>
            <CardTitle className="text-2xl">{stats.withClid}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Within 72h CTWA Window</CardDescription>
            <CardTitle className="text-2xl text-emerald-500">
              {stats.within72h}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative w-full max-w-sm">
              <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Search lead, source ID, or CTWA click ID..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-8"
              />
            </div>
            <Select
              value={sourceTypeFilter}
              onValueChange={(v) => setSourceTypeFilter(v ?? "ALL")}
            >
              <SelectTrigger className="w-[180px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Source Types</SelectItem>
                {sourceTypes.map((st) => (
                  <SelectItem key={st} value={st}>
                    {st}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 text-center">
              <Megaphone className="mb-3 h-10 w-10 text-muted-foreground/60" />
              <p className="text-sm font-medium">
                No campaign attribution events yet
              </p>
              <p className="mt-1 max-w-md text-xs text-muted-foreground">
                When leads message you from Meta Click-to-WhatsApp Ads, their
                ad ID, referral URL, and CTWA click ID will appear here.
              </p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Lead</TableHead>
                  <TableHead>Source Type</TableHead>
                  <TableHead>Source / Ad ID</TableHead>
                  <TableHead>CTWA Click ID</TableHead>
                  <TableHead>First Seen</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filtered.map((item) => {
                  const lead = leadMap.get(item.lead_id);
                  return (
                    <TableRow key={item.id}>
                      <TableCell>
                        <div className="font-medium">
                          {lead?.name ?? item.lead_id.slice(0, 8)}
                        </div>
                        {lead?.phone && (
                          <div className="text-xs text-muted-foreground">
                            {lead.phone}
                          </div>
                        )}
                      </TableCell>
                      <TableCell>
                        <Badge variant="secondary">{item.source_type}</Badge>
                      </TableCell>
                      <TableCell className="max-w-xs">
                        <div className="truncate font-mono text-xs">
                          {item.source_id || "—"}
                        </div>
                        {item.source_url && (
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
                          >
                            Ad URL
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </TableCell>
                      <TableCell className="max-w-[180px] truncate font-mono text-xs text-muted-foreground">
                        {item.ctwa_clid || "—"}
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {formatRelativeTime(item.first_seen_at)}
                      </TableCell>
                      <TableCell className="text-right">
                        {item.conversation_id && (
                          <Link
                            href={`/dashboard/inbox?conversation=${item.conversation_id}`}
                          >
                            <Button size="sm" variant="outline">
                              <MessageSquare className="mr-1.5 h-3.5 w-3.5" />
                              Open Chat
                            </Button>
                          </Link>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
