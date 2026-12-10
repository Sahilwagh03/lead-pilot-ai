import { Headset, IndianRupee, Megaphone, ShieldCheck, Wrench, type LucideIcon } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export type Category = {
  key: "marketing" | "utility" | "authentication" | "service";
  name: string;
  description: string;
  /** Rupees per delivered message. */
  rate: number;
  icon: LucideIcon;
  /** Tailwind classes for the icon tile. */
  tone: string;
};

/** Meta's WhatsApp Business rates for India, per message. Update here when Meta changes them. */
export const CATEGORIES: Category[] = [
  {
    key: "marketing",
    name: "Marketing",
    description: "Promotions, newsletters, offers and custom outbound campaigns.",
    rate: 0.8631,
    icon: Megaphone,
    tone: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
  },
  {
    key: "utility",
    name: "Utility",
    description: "Transactional updates, order alerts, billing and system notifications.",
    rate: 0.115,
    icon: Wrench,
    tone: "bg-primary/10 text-primary",
  },
  {
    key: "authentication",
    name: "Authentication",
    description: "One-time passcodes, multi-factor codes and login verifications.",
    rate: 0.115,
    icon: ShieldCheck,
    tone: "bg-violet-500/10 text-violet-600 dark:text-violet-400",
  },
  {
    key: "service",
    name: "Service",
    description: "Customer support, inbound assistance and live-agent interactions.",
    rate: 0.115,
    icon: Headset,
    tone: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  },
];

export function MessagePricingCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <IndianRupee className="h-4 w-4" />
          WhatsApp message pricing
        </CardTitle>
        <CardDescription>
          What Meta charges per message, by template type. Rates are for India and can change.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {CATEGORIES.map(({ name, description, rate, icon: Icon, tone }) => (
          <div key={name} className="flex flex-col rounded-lg border p-4">
            <div className="flex items-center gap-3">
              <span className={`flex size-9 items-center justify-center rounded-lg ${tone}`}>
                <Icon className="size-4" />
              </span>
              <span className="font-medium">{name}</span>
            </div>
            <p className="mt-3 flex-1 text-xs text-muted-foreground">{description}</p>
            <div className="mt-4 border-t pt-3">
              <p className="text-2xl font-bold tabular-nums">₹{rate.toFixed(4)}</p>
              <p className="text-xs text-muted-foreground">per message</p>
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
