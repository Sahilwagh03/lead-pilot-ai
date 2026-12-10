"use client";

import { MessageCircle } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { CATEGORIES } from "@/components/messaging/message-pricing-card";
import { useWhatsAppUsage } from "@/hooks/use-dashboard";

const inr = (n: number) => `₹${n.toFixed(2)}`;

/**
 * Estimated Meta bill: charged messages of each type × that type's rate on the pricing card.
 * Free messages (first 1,000 service messages a month, Click-to-WhatsApp ad windows) are
 * counted separately by the backend and cost nothing.
 */
export function WhatsAppSpendCard() {
  const { data, isLoading } = useWhatsAppUsage();
  const rows = CATEGORIES.map((c) => {
    const count = data?.[c.key] ?? 0;
    return { ...c, count, cost: count * c.rate };
  });
  const free = (data?.free_service_tier ?? 0) + (data?.free_entry_point ?? 0);
  const totalSent = rows.reduce((sum, r) => sum + r.count, 0) + free;
  const totalCost = rows.reduce((sum, r) => sum + r.cost, 0);

  return (
    <Card className="border-primary/20 bg-gradient-to-br from-[#0052D4]/10 via-transparent to-[#1A7BFF]/5">
      <CardHeader>
        <CardTitle className="text-base flex items-center gap-2">
          <MessageCircle className="h-4 w-4" />
          WhatsApp Usage
        </CardTitle>
        <CardDescription>
          {totalSent.toLocaleString()} delivered · {free.toLocaleString()} free
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2 text-xs">
        {isLoading ? (
          <Skeleton className="h-28 w-full" />
        ) : (
          <>
            {rows.map((r) => (
              <div key={r.key} className="flex justify-between">
                <span className="text-muted-foreground">
                  {r.name} <span className="tabular-nums">× {r.count.toLocaleString()}</span>
                </span>
                <span className="font-medium tabular-nums">{inr(r.cost)}</span>
              </div>
            ))}
            <div
              className="flex justify-between"
              title="Meta doesn't charge for the first 1,000 service messages each month, or for messages in the free window after someone messages you from a Click-to-WhatsApp ad."
            >
              <span className="text-muted-foreground">
                Free <span className="tabular-nums">× {free.toLocaleString()}</span>
              </span>
              <span className="font-medium tabular-nums">{inr(0)}</span>
            </div>
            <div className="flex justify-between pt-2 border-t">
              <span className="text-muted-foreground">Estimated Cost</span>
              <span className="font-semibold tabular-nums">{inr(totalCost)}</span>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
