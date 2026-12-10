"use client";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { type TemplateSnapshot, type VariableMapping, useCustomFields } from "@/hooks/use-messaging";

const SOURCES: Record<string, string> = {
  LEAD_FIRST_NAME: "Customer first name",
  LEAD_NAME: "Customer full name",
  BUSINESS_NAME: "My business name",
  INTERESTED_SERVICE: "Service they asked about",
  MEETING_TIME: "Meeting time",
  MEETING_LINK: "Meeting link",
  STATIC: "Fixed text",
};

export function templateVariableKeys(t: Pick<TemplateSnapshot, "header_text" | "body_text" | "header_format"> | null | undefined): string[] {
  if (!t) return [];
  const idx = (s?: string | null) => [...new Set([...(s ?? "").matchAll(/\{\{(\d+)\}\}/g)].map((m) => Number(m[1])))].sort((a, b) => a - b);
  const header = !t.header_format || t.header_format === "TEXT" ? idx(t.header_text).map((i) => `header.${i}`) : [];
  return [...header, ...idx(t.body_text).map((i) => `body.${i}`)];
}

export function fillPreview(t: TemplateSnapshot, mapping: VariableMapping): string {
  const fill = (text: string, part: string) =>
    text.replace(/\{\{(\d+)\}\}/g, (m, n) => {
      const item = mapping[`${part}.${n}`];
      if (!item) return m;
      if (item.source === "STATIC") return item.value || m;
      if (item.source === "CUSTOM_FIELD") return `[${item.key}]`;
      return `[${SOURCES[item.source] ?? item.source}]`;
    });
  return [t.header_text && (!t.header_format || t.header_format === "TEXT") ? `*${fill(t.header_text, "header")}*` : "",
    fill(t.body_text, "body"), t.footer_text ?? ""].filter(Boolean).join("\n\n");
}

export function VariableMappingEditor({ template, value, onChange, meetingVars = false }: {
  template: TemplateSnapshot | null | undefined;
  value: VariableMapping;
  onChange: (m: VariableMapping) => void;
  meetingVars?: boolean;
}) {
  const { data: fields = [] } = useCustomFields();
  const keys = templateVariableKeys(template);
  if (!keys.length) return <p className="text-xs text-muted-foreground">This template has no variables.</p>;
  const sources = Object.entries(SOURCES).filter(([k]) => meetingVars || !k.startsWith("MEETING"));

  return (
    <div className="space-y-3">
      {keys.map((k) => {
        const item = value[k] ?? { source: "LEAD_FIRST_NAME", fallback: "there" };
        const sel = item.source === "CUSTOM_FIELD" ? `CF:${item.key}` : item.source;
        const update = (patch: Partial<typeof item>) => onChange({ ...value, [k]: { ...item, ...patch } });
        return (
          <div key={k} className="grid items-end gap-2 sm:grid-cols-[5rem_1fr_1fr]">
            <Label className="pb-2 font-mono text-xs">{`{{${k.split(".")[1]}}}`}{k.startsWith("header") ? " (title)" : ""}</Label>
            <Select value={sel} onValueChange={(v) =>
              v.startsWith("CF:") ? update({ source: "CUSTOM_FIELD", key: v.slice(3) }) : update({ source: v, key: undefined })}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {sources.map(([s, l]) => <SelectItem key={s} value={s}>{l}</SelectItem>)}
                {fields.map((f) => <SelectItem key={f.key} value={`CF:${f.key}`}>{f.label}</SelectItem>)}
              </SelectContent>
            </Select>
            {item.source === "STATIC" ? (
              <Input placeholder="Text to show" value={item.value ?? ""} onChange={(e) => update({ value: e.target.value })} />
            ) : (
              <Input placeholder="If empty, use…" value={item.fallback ?? ""} onChange={(e) => update({ fallback: e.target.value })} />
            )}
          </div>
        );
      })}
    </div>
  );
}

export function defaultMapping(template: TemplateSnapshot | null | undefined): VariableMapping {
  const out: VariableMapping = {};
  templateVariableKeys(template).forEach((k, i) => {
    out[k] = i === 0 ? { source: "LEAD_FIRST_NAME", fallback: "there" } : { source: "STATIC", value: "" };
  });
  return out;
}
