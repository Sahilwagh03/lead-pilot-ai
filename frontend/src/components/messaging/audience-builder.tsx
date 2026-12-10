"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  FileSpreadsheet,
  Plus,
  SlidersHorizontal,
  Tag,
  Users,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  type AudienceFilter,
  type LeadImport,
  useAudiencePreview,
  useCustomFields,
  useLeadImports,
  useTags,
} from "@/hooks/use-messaging";
import { cn } from "@/lib/utils";

const STATUSES = [
  "NEW",
  "AI_ENGAGED",
  "QUALIFYING",
  "QUALIFIED",
  "FOLLOW_UP_REQUIRED",
  "HUMAN_HANDOFF",
  "CONVERTED",
];
const TEMPS = ["HOT", "WARM", "COLD"];
const OPS: Record<string, string> = {
  eq: "is",
  neq: "is not",
  contains: "contains",
  gt: "more than",
  lt: "less than",
  exists: "is filled",
};

function Chips({
  options,
  value,
  onChange,
  label,
}: {
  options: { id: string; name: string }[];
  value: string[];
  onChange: (v: string[]) => void;
  label: (s: string) => string;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {options.map((o) => {
        const on = value.includes(o.id);
        return (
          <button
            key={o.id}
            type="button"
            onClick={() =>
              onChange(on ? value.filter((x) => x !== o.id) : [...value, o.id])
            }
            className={cn(
              "rounded-full border px-2.5 py-1 text-xs transition-colors",
              on
                ? "border-primary bg-primary/10 text-primary"
                : "text-muted-foreground hover:bg-muted",
            )}
          >
            {label(o.name)}
          </button>
        );
      })}
    </div>
  );
}

const pretty = (s: string) =>
  s
    .replace(/_/g, " ")
    .toLowerCase()
    .replace(/^\w/, (c) => c.toUpperCase());

/** "Diwali customers · 12 Dec, 4:30 PM · 240 people": the list name, then date and size. */
function listLabel(i: LeadImport): string {
  const n = i.created_count + i.updated_count;
  const date = new Date(i.created_at).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
  const name = i.name || i.file_name || (i.source_type === "URL" ? "Linked sheet" : "Pasted list");
  return `${name} · ${date} · ${n} ${n === 1 ? "person" : "people"}`;
}

type Mode = "all" | "list" | "tag" | "custom";

const MODES: Array<{
  id: Mode;
  label: string;
  hint: string;
  icon: typeof Users;
}> = [
  { id: "all", label: "Everyone", hint: "All your customers", icon: Users },
  {
    id: "list",
    label: "An imported list",
    hint: "People from a file you uploaded",
    icon: FileSpreadsheet,
  },
  {
    id: "tag",
    label: "People with a tag",
    hint: "e.g. VIP, Pune, Diwali list",
    icon: Tag,
  },
  {
    id: "custom",
    label: "Custom filters",
    hint: "Status, temperature, fields",
    icon: SlidersHorizontal,
  },
];

const isSet = (v: unknown) =>
  Array.isArray(v)
    ? v.length > 0
    : v !== undefined && v !== null && v !== false && v !== "";

/** Which simple choice a filter corresponds to; anything mixed is "custom". */
function modeOf(f: AudienceFilter): Mode {
  const keys = Object.entries(f)
    .filter(([, v]) => isSet(v))
    .map(([k]) => k);
  if (!keys.length) return "all";
  if (keys.length === 1 && keys[0] === "import_ids") return "list";
  if (keys.length === 1 && keys[0] === "tag_ids_any") return "tag";
  return "custom";
}

export function AudienceBuilder({
  value,
  onChange,
  showCount = true,
}: {
  value: AudienceFilter;
  onChange: (f: AudienceFilter) => void;
  showCount?: boolean;
}) {
  const { data: tags = [] } = useTags();
  const { data: fields = [] } = useCustomFields();
  const { data: imports = [] } = useLeadImports();
  const { data: summary, isFetching } = useAudiencePreview(value, showCount);
  const custom = value.custom ?? [];
  const lists = imports.filter((i) => i.status === "COMPLETED");

  // The picked choice is kept while its picker is still empty (e.g. "An imported list"
  // before a list is ticked). If the filter is changed from outside (AI assistant),
  // the choice follows the new filter.
  const [picked, setPicked] = useState<Mode | null>(null);
  const emitted = useRef(value);
  useEffect(() => {
    if (value !== emitted.current) setPicked(null);
  }, [value]);
  const emit = (f: AudienceFilter) => {
    emitted.current = f;
    onChange(f);
  };
  const set = (patch: Partial<AudienceFilter>) => emit({ ...value, ...patch });
  const mode: Mode = picked ?? modeOf(value);

  const choose = (m: Mode) => {
    setPicked(m);
    if (m === "custom") return; // keep whatever is set and show every filter
    emit(
      m === "list"
        ? { import_ids: value.import_ids ?? [] }
        : m === "tag"
          ? { tag_ids_any: value.tag_ids_any ?? [] }
          : {},
    );
  };

  return (
    <div className="space-y-5">
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {MODES.map((m) => {
          const on = mode === m.id;
          const Icon = m.icon;
          return (
            <button
              key={m.id}
              type="button"
              onClick={() => choose(m.id)}
              className={cn(
                "flex items-start gap-2.5 rounded-lg border p-3 text-left transition-colors",
                on ? "border-primary bg-primary/10" : "hover:bg-muted",
              )}
            >
              <Icon
                className={cn(
                  "mt-0.5 size-4 shrink-0",
                  on ? "text-primary" : "text-muted-foreground",
                )}
              />
              <span>
                <span
                  className={cn(
                    "block text-sm font-medium",
                    on && "text-primary",
                  )}
                >
                  {m.label}
                </span>
                <span className="block text-xs text-muted-foreground">
                  {m.hint}
                </span>
              </span>
            </button>
          );
        })}
      </div>

      {mode === "list" && (
        <div className="space-y-2">
          <Label className="text-xs">Pick one or more lists</Label>
          {lists.length ? (
            <Chips
              options={lists.map((i) => ({
                id: i.id,
                name: listLabel(i),
              }))}
              value={value.import_ids ?? []}
              onChange={(v) => set({ import_ids: v })}
              label={(s) => s}
            />
          ) : (
            <p className="text-sm text-muted-foreground">
              No imported lists yet.{" "}
              <Link href="/dashboard/leads/import" className="underline">
                Import a list
              </Link>{" "}
              first.
            </p>
          )}
        </div>
      )}

      {mode === "tag" && (
        <div className="space-y-2">
          <Label className="text-xs">Has any of these tags</Label>
          {tags.length ? (
            <Chips
              options={tags}
              value={value.tag_ids_any ?? []}
              onChange={(v) => set({ tag_ids_any: v })}
              label={(s) => s}
            />
          ) : (
            <p className="text-sm text-muted-foreground">
              No tags yet. Tags are added when you import a list or tag leads in
              the pipeline.
            </p>
          )}
        </div>
      )}

      {mode === "custom" && (
        <div className="space-y-5">
          {tags.length > 0 && (
            <div className="space-y-2">
              <Label className="text-xs">Has any of these tags</Label>
              <Chips
                options={tags}
                value={value.tag_ids_any ?? []}
                onChange={(v) => set({ tag_ids_any: v })}
                label={(s) => s}
              />
            </div>
          )}
          <div className="space-y-2">
            <Label className="text-xs">
              Lead status (empty = all except lost/spam)
            </Label>
            <Chips
              options={STATUSES.map((s) => ({ id: s, name: s }))}
              value={value.statuses ?? []}
              onChange={(v) => set({ statuses: v })}
              label={pretty}
            />
          </div>
          <div className="space-y-2">
            <Label className="text-xs">Temperature</Label>
            <Chips
              options={TEMPS.map((s) => ({ id: s, name: s }))}
              value={value.temperatures ?? []}
              onChange={(v) => set({ temperatures: v })}
              label={pretty}
            />
          </div>
          {lists.length > 0 && (
            <div className="space-y-2">
              <Label className="text-xs">From an imported list</Label>
              <Chips
                options={lists.map((i) => ({
                  id: i.id,
                  name: listLabel(i),
                }))}
                value={value.import_ids ?? []}
                onChange={(v) => set({ import_ids: v })}
                label={(s) => s}
              />
            </div>
          )}
          <div className="space-y-2">
            <Label className="text-xs">Custom field conditions</Label>
            {custom.map((c, i) => (
              <div key={i} className="flex items-center gap-2">
                <Select
                  value={c.key}
                  onValueChange={(k) =>
                    set({
                      custom: custom.map((x, j) =>
                        j === i ? { ...x, key: k } : x,
                      ),
                    })
                  }
                >
                  <SelectTrigger className="w-40">
                    <SelectValue placeholder="Field" />
                  </SelectTrigger>
                  <SelectContent>
                    {fields.map((f) => (
                      <SelectItem key={f.key} value={f.key}>
                        {f.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Select
                  value={c.op}
                  onValueChange={(op) =>
                    set({
                      custom: custom.map((x, j) =>
                        j === i ? { ...x, op } : x,
                      ),
                    })
                  }
                >
                  <SelectTrigger className="w-32">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {Object.entries(OPS).map(([k, l]) => (
                      <SelectItem key={k} value={k}>
                        {l}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {c.op !== "exists" && (
                  <Input
                    className="flex-1"
                    value={c.value ?? ""}
                    placeholder="Value"
                    onChange={(e) =>
                      set({
                        custom: custom.map((x, j) =>
                          j === i ? { ...x, value: e.target.value } : x,
                        ),
                      })
                    }
                  />
                )}
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() =>
                    set({ custom: custom.filter((_, j) => j !== i) })
                  }
                >
                  <X className="size-4" />
                </Button>
              </div>
            ))}
            <Button
              variant="outline"
              size="sm"
              disabled={!fields.length}
              onClick={() =>
                set({
                  custom: [
                    ...custom,
                    { key: fields[0]?.key ?? "", op: "eq", value: "" },
                  ],
                })
              }
            >
              <Plus className="size-3.5" /> Add condition
            </Button>
            {!fields.length && (
              <p className="text-xs text-muted-foreground">
                Import a list to get custom fields like city or favourite dish.
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Switch
              checked={!!value.never_messaged}
              onCheckedChange={(v) => set({ never_messaged: v || undefined })}
            />
            <span className="text-sm">Only people who never messaged us</span>
          </div>
        </div>
      )}

      {showCount && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/40 p-3 text-sm">
          <Users className="size-4 text-primary" />
          {summary ? (
            <>
              <span className="font-semibold">
                {summary.sendable} will receive this
              </span>
              {summary.opted_out > 0 && (
                <Badge variant="secondary">
                  {summary.opted_out} unsubscribed
                </Badge>
              )}
              {summary.no_consent > 0 && (
                <Badge variant="secondary">
                  {summary.no_consent} without consent
                </Badge>
              )}
            </>
          ) : (
            <span className="text-muted-foreground">Counting…</span>
          )}
          {isFetching && summary && (
            <span className="text-xs text-muted-foreground">updating…</span>
          )}
        </div>
      )}
    </div>
  );
}
