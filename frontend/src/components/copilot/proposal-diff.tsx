"use client";

import type { FieldDiff } from "@/types/api";
import { Badge } from "@/components/ui/badge";

interface ProposalDiffProps {
  diffs: FieldDiff[];
}

function formatValue(val: unknown): string {
  if (val === null || val === undefined) return "(none)";
  if (typeof val === "string") return val;
  return JSON.stringify(val, null, 2);
}

const FIELD_LABELS: Record<string, string> = {
  company_profile: "Company Profile",
  services_and_pricing: "Services & Pricing",
  portfolio_items: "Portfolio",
  communication_config: "AI Tone & Persona",
  qualification_config: "Qualification",
  business_policies: "Policies & FAQs",
  handoff_config: "Handoff Rules",
  additional_knowledge: "Additional Knowledge",
};

export function ProposalDiff({ diffs }: ProposalDiffProps) {
  if (!diffs.length) {
    return <p className="text-sm text-muted-foreground">No changes.</p>;
  }

  return (
    <div className="space-y-3">
      {diffs.map((diff, i) => (
        <div key={i} className="rounded-lg border overflow-hidden">
          <div className="bg-muted/60 px-3 py-2 flex items-center gap-2">
            <Badge variant="outline" className="font-mono text-xs">
              {diff.path}
            </Badge>
            <span className="text-xs text-muted-foreground">
              {FIELD_LABELS[diff.path] ?? diff.path}
            </span>
          </div>
          <div className="grid grid-cols-2 divide-x">
            <div className="px-3 py-2 bg-red-50 dark:bg-red-950/20">
              <p className="mb-1 text-[10px] font-semibold uppercase text-red-600 dark:text-red-400">
                Before
              </p>
              <pre className="whitespace-pre-wrap break-words text-xs text-red-800 dark:text-red-300 font-mono max-h-40 overflow-y-auto">
                {formatValue(diff.before)}
              </pre>
            </div>
            <div className="px-3 py-2 bg-green-50 dark:bg-green-950/20">
              <p className="mb-1 text-[10px] font-semibold uppercase text-green-600 dark:text-green-400">
                After
              </p>
              <pre className="whitespace-pre-wrap break-words text-xs text-green-800 dark:text-green-300 font-mono max-h-40 overflow-y-auto">
                {formatValue(diff.after)}
              </pre>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
