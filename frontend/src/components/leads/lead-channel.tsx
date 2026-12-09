import { InstagramLogo, WhatsAppLogo } from "@/components/brand/channel-icons";
import type { Lead } from "@/types/api";

export type LeadChannel = "WHATSAPP" | "INSTAGRAM";

type LeadIdentity = Pick<
  Lead,
  "whatsapp_phone" | "instagram_user_id" | "instagram_username"
>;

/** Which messaging channel a lead came from (a lead has either a phone or an Instagram id). */
export function getLeadChannel(lead: LeadIdentity): LeadChannel {
  return !lead.whatsapp_phone && (lead.instagram_user_id || lead.instagram_username)
    ? "INSTAGRAM"
    : "WHATSAPP";
}

/**
 * True when the customer's latest message hasn't been answered yet (by the AI or a
 * human): either nobody has replied, or the customer wrote again after our last reply.
 */
export function isAwaitingReply(
  lead: Pick<Lead, "last_customer_message_at" | "last_agent_message_at">
): boolean {
  if (!lead.last_customer_message_at) return false;
  if (!lead.last_agent_message_at) return true;
  return (
    new Date(lead.last_customer_message_at).getTime() >
    new Date(lead.last_agent_message_at).getTime()
  );
}

/** Amber pill shown on leads whose latest message is still unanswered. */
export function AwaitingReplyBadge() {
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300"
      title="The customer's latest message hasn't been answered yet"
    >
      <span className="relative flex h-1.5 w-1.5">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-500 opacity-75" />
        <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-amber-500" />
      </span>
      Awaiting reply
    </span>
  );
}

/** Human-readable handle: "+91…" for WhatsApp, "@username" for Instagram. */
export function getLeadContactLabel(lead: LeadIdentity): string {
  if (lead.whatsapp_phone) {
    return lead.whatsapp_phone.startsWith("+")
      ? lead.whatsapp_phone
      : `+${lead.whatsapp_phone}`;
  }
  if (lead.instagram_username) return `@${lead.instagram_username}`;
  return "Instagram user";
}

const CHANNEL_META: Record<LeadChannel, { label: string; className: string }> = {
  WHATSAPP: {
    label: "WhatsApp",
    className:
      "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  },
  INSTAGRAM: {
    label: "Instagram",
    className: "border-pink-500/30 bg-pink-500/10 text-pink-700 dark:text-pink-300",
  },
};

export function LeadChannelIcon({
  channel,
  className = "h-4 w-4",
}: {
  channel: LeadChannel;
  className?: string;
}) {
  return channel === "INSTAGRAM" ? (
    <InstagramLogo className={className} />
  ) : (
    <WhatsAppLogo className={className} />
  );
}

/** Pill showing the channel icon and name, e.g. [● WhatsApp]. */
export function LeadChannelBadge({ lead }: { lead: LeadIdentity }) {
  const channel = getLeadChannel(lead);
  const meta = CHANNEL_META[channel];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${meta.className}`}
    >
      <LeadChannelIcon channel={channel} className="h-3.5 w-3.5" />
      {meta.label}
    </span>
  );
}

/**
 * The lead's handle for its channel. Instagram usernames link to the profile;
 * clicks don't bubble so the surrounding table row doesn't open.
 */
export function LeadContactHandle({ lead }: { lead: LeadIdentity }) {
  const label = getLeadContactLabel(lead);
  if (getLeadChannel(lead) === "INSTAGRAM" && lead.instagram_username) {
    return (
      <a
        href={`https://www.instagram.com/${encodeURIComponent(lead.instagram_username)}/`}
        target="_blank"
        rel="noopener noreferrer"
        onClick={(e) => e.stopPropagation()}
        className="hover:text-foreground hover:underline"
      >
        {label}
      </a>
    );
  }
  return <span className="tabular-nums">{label}</span>;
}
