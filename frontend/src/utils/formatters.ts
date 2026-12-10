import axios, { AxiosError } from "axios";

export function formatDateTime(isoString?: string | null): string {
  if (!isoString) return "—";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function formatRelativeTime(isoString?: string | null): string {
  if (!isoString) return "—";
  const date = new Date(isoString);
  const diffMs = Date.now() - date.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export function formatCurrency(amount?: number | null, currency = "INR"): string {
  if (amount === null || amount === undefined) return "—";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  }).format(amount);
}

export function extractApiErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<{
      detail?: string | { msg?: string }[];
      error?: { message?: string };
      message?: string;
    }>;
    const data = axiosErr.response?.data;
    if (data?.error?.message) return data.error.message;
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
      return data.detail[0].msg;
    }
    if (data?.message) return data.message;
    return axiosErr.message || "Request failed";
  }
  if (error instanceof Error) return error.message;
  return "An unexpected error occurred";
}

export function getStatusColorClass(status: string): string {
  switch (status) {
    case "NEW":
      return "bg-sky-500/15 text-sky-700 border-sky-500/30 dark:text-sky-300";
    case "AI_ENGAGED":
    case "AI_ACTIVE":
      return "bg-indigo-500/15 text-indigo-700 border-indigo-500/30 dark:text-indigo-300";
    case "QUALIFYING":
      return "bg-violet-500/15 text-violet-700 border-violet-500/30 dark:text-violet-300";
    case "QUALIFIED":
    case "PUBLISHED":
      return "bg-emerald-500/15 text-emerald-700 border-emerald-500/30 dark:text-emerald-300";
    case "FOLLOW_UP_REQUIRED":
    case "AI_PAUSED":
      return "bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300";
    case "HUMAN_HANDOFF":
    case "HUMAN_ACTIVE":
      return "bg-orange-500/15 text-orange-700 border-orange-500/30 dark:text-orange-300";
    case "CONVERTED":
      return "bg-teal-500/15 text-teal-700 border-teal-500/30 dark:text-teal-300";
    case "LOST":
      return "bg-rose-500/15 text-rose-700 border-rose-500/30 dark:text-rose-300";
    case "SPAM":
      return "bg-zinc-500/15 text-zinc-600 border-zinc-500/30 dark:text-zinc-400";
    case "DRAFT":
    default:
      return "bg-slate-500/15 text-slate-700 border-slate-500/30 dark:text-slate-300";
  }
}

export function getStatusBadgeVariant(
  status: string
): "default" | "secondary" | "destructive" | "outline" {
  switch (status) {
    case "QUALIFIED":
    case "CONVERTED":
    case "PUBLISHED":
    case "AI_ACTIVE":
      return "default";
    case "HUMAN_HANDOFF":
    case "LOST":
    case "SPAM":
      return "destructive";
    case "QUALIFYING":
    case "AI_ENGAGED":
    case "FOLLOW_UP_REQUIRED":
    case "HUMAN_ACTIVE":
      return "secondary";
    default:
      return "outline";
  }
}

export function getTemperatureColorClass(temp: string): string {
  switch (temp) {
    case "HOT":
      return "bg-red-500/15 text-red-700 border-red-500/30 dark:text-red-300";
    case "WARM":
      return "bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300";
    case "COLD":
      return "bg-cyan-500/15 text-cyan-700 border-cyan-500/30 dark:text-cyan-300";
    default:
      return "bg-slate-500/15 text-slate-600 border-slate-500/30 dark:text-slate-300";
  }
}

/**
 * Avatar palette tuned to the dashboard: cool tones around the brand blue
 * (#0057e7) on neutral grey. Each keeps white initials at >= 4.5:1 contrast.
 */
const AVATAR_PALETTE = [
  "#0057e7", // brand blue
  "#1e40af", // deep blue
  "#0369a1", // sky
  "#0e7490", // cyan
  "#0f766e", // teal
  "#047857", // emerald
  "#4338ca", // indigo
  "#6d28d9", // violet
  "#7e22ce", // purple
  "#475569", // slate
] as const;

/**
 * Deterministic avatar background for a name: the same name always maps to the
 * same palette color, so nothing needs to be stored on the user record.
 * Uses a 32-bit FNV-1a hash of the normalized name to pick the palette slot.
 */
export function getAvatarColor(name: string | null | undefined): string {
  const key = (name ?? "").trim().toLowerCase();
  let hash = 0x811c9dc5;
  for (let i = 0; i < key.length; i++) {
    hash ^= key.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return AVATAR_PALETTE[(hash >>> 0) % AVATAR_PALETTE.length];
}
