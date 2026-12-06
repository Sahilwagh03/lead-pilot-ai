"use client";

import { CheckCircle2, Circle } from "lucide-react";
import { evaluatePasswordStrength } from "@/utils/password";

export function PasswordChecklist({ password }: { password: string }) {
  const { checks } = evaluatePasswordStrength(password);

  return (
    <div className="rounded-md border bg-muted/30 p-2.5 space-y-1">
      <p className="text-[11px] font-medium text-muted-foreground mb-1">
        Password requirements:
      </p>
      <div className="grid grid-cols-1 gap-1">
        {checks.map((check) => (
          <div
            key={check.label}
            className="flex items-center gap-1.5 text-[11px]"
          >
            {check.passed ? (
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
            ) : (
              <Circle className="h-3.5 w-3.5 text-muted-foreground/60 shrink-0" />
            )}
            <span
              className={
                check.passed ? "text-emerald-400" : "text-muted-foreground"
              }
            >
              {check.label}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
