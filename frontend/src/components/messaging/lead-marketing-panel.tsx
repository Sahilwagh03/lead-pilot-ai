"use client";

import { BellOff, BellRing } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { useSetLeadOptOut } from "@/hooks/use-messaging";
import type { Lead } from "@/types/api";

const SOURCE: Record<string, string> = {
  KEYWORD: "replied STOP",
  META_BLOCKED: "blocked marketing on WhatsApp",
  AGENT: "set by your team",
  IMPORT: "from an imported list",
};

export function LeadMarketingPanel({ lead }: { lead: Lead }) {
  const setOptOut = useSetLeadOptOut();
  const optedOut = Boolean(lead.marketing_opt_out_at);
  const fields = Object.entries(lead.custom_fields ?? {});
  return (
    <div className="space-y-3 rounded-lg border p-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs">
          {optedOut ? <BellOff className="h-3.5 w-3.5 text-destructive" /> : <BellRing className="h-3.5 w-3.5 text-primary" />}
          <div>
            <p className="font-semibold">{optedOut ? "Unsubscribed from campaigns" : "Receives campaigns"}</p>
            <p className="text-muted-foreground">
              {optedOut
                ? SOURCE[lead.marketing_opt_out_source ?? ""] ?? "opted out"
                : lead.consent_source
                  ? `Consent: ${lead.consent_source.replace(/_/g, " ").toLowerCase()}`
                  : "No consent recorded"}
            </p>
          </div>
        </div>
        <Switch checked={!optedOut} disabled={setOptOut.isPending}
          onCheckedChange={(on) => setOptOut.mutate({ leadId: lead.id, opted_out: !on })} />
      </div>
      {fields.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {fields.map(([k, v]) => (
            <Badge key={k} variant="secondary" className="text-[11px] font-normal">
              {k.replace(/_/g, " ")}: {String(v)}
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}
