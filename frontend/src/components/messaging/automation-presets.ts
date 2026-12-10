import type { SequenceInput } from "@/hooks/use-messaging";

const H = 60;
const D = 24 * 60;

export const PRESETS: Record<string, { title: string; blurb: string; seq: SequenceInput }> = {
  "no-reply": {
    title: "Nudge leads who went quiet",
    blurb: "If a lead stops replying, check in after a day, then again after 3 days.",
    seq: {
      name: "No-reply nudge", description: null, trigger_type: "NO_REPLY", trigger_config: { hours: 24 },
      entry_filter: { statuses: ["AI_ENGAGED", "QUALIFYING", "QUALIFIED", "FOLLOW_UP_REQUIRED"] },
      exit_rules: { on_reply: true, on_statuses: ["CONVERTED", "LOST", "SPAM"] }, ignore_quiet_hours: false,
      steps: [
        { delay_minutes: 0, message_kind: "TEXT_OR_TEMPLATE", text_body: "Hi {{first_name}}, just checking in. Do you have any questions I can help with?", variable_mapping: {}, skip_if_window_closed: true },
        { delay_minutes: 2 * D, message_kind: "TEMPLATE", variable_mapping: {}, skip_if_window_closed: true },
      ],
    },
  },
  "meeting-reminder": {
    title: "Meeting reminders",
    blurb: "Remind the lead a day before and an hour before their booked meeting.",
    seq: {
      name: "Meeting reminders", description: null, trigger_type: "MEETING_BOOKED", trigger_config: { anchor: "MEETING_START" },
      entry_filter: {}, exit_rules: { on_reply: false, on_statuses: ["LOST", "SPAM"] }, ignore_quiet_hours: false,
      steps: [
        { delay_minutes: -1 * D, message_kind: "TEMPLATE", variable_mapping: {}, skip_if_window_closed: true },
        { delay_minutes: -1 * H, message_kind: "TEXT_OR_TEMPLATE", text_body: "See you in an hour, {{first_name}}! Join here: {{meeting_link}}", variable_mapping: {}, skip_if_window_closed: true },
      ],
    },
  },
  birthday: {
    title: "Birthday wishes",
    blurb: "Send a wish (and an offer) on the customer's birthday. Great for restaurants and salons.",
    seq: {
      name: "Birthday wish", description: null, trigger_type: "CUSTOM_DATE",
      trigger_config: { field_key: "birthday", offset_days: 0, send_time: "10:00", yearly: true },
      entry_filter: {}, exit_rules: { on_reply: true, on_statuses: ["SPAM"] }, ignore_quiet_hours: false,
      steps: [{ delay_minutes: 0, message_kind: "TEMPLATE", variable_mapping: {}, skip_if_window_closed: true }],
    },
  },
  "after-convert": {
    title: "Thank you after a sale",
    blurb: "When a lead is marked converted, say thanks and ask for a review 3 days later.",
    seq: {
      name: "Post-sale thank you", description: null, trigger_type: "STATUS_CHANGED", trigger_config: { to_statuses: ["CONVERTED"] },
      entry_filter: {}, exit_rules: { on_reply: true, on_statuses: ["SPAM"] }, ignore_quiet_hours: false,
      steps: [
        { delay_minutes: 2 * H, message_kind: "TEXT_OR_TEMPLATE", text_body: "Thank you for choosing {{business_name}}, {{first_name}}! We're here if you need anything.", variable_mapping: {}, skip_if_window_closed: true },
        { delay_minutes: 3 * D, message_kind: "TEMPLATE", variable_mapping: {}, skip_if_window_closed: true },
      ],
    },
  },
  blank: {
    title: "Start from scratch",
    blurb: "Pick your own trigger and messages.",
    seq: {
      name: "New sequence", description: null, trigger_type: "MANUAL", trigger_config: {}, entry_filter: {},
      exit_rules: { on_reply: true, on_statuses: ["CONVERTED", "LOST", "SPAM"] }, ignore_quiet_hours: false,
      steps: [{ delay_minutes: 0, message_kind: "TEMPLATE", variable_mapping: {}, skip_if_window_closed: true }],
    },
  },
};

export const TRIGGER_LABEL: Record<string, string> = {
  NO_REPLY: "Lead stops replying",
  MEETING_BOOKED: "Meeting booked",
  STATUS_CHANGED: "Lead status changes",
  CUSTOM_DATE: "A date (birthday, anniversary…)",
  MANUAL: "Added by hand",
};

export function describeDelay(min: number, anchor?: string): string {
  if (min === 0) return anchor === "MEETING_START" ? "At meeting start" : "Right away";
  const abs = Math.abs(min);
  const txt = abs % (24 * 60) === 0 ? `${abs / (24 * 60)} day${abs === 24 * 60 ? "" : "s"}` : abs % 60 === 0 ? `${abs / 60} hour${abs === 60 ? "" : "s"}` : `${abs} min`;
  if (min < 0) return `${txt} before the meeting`;
  return anchor === "MEETING_START" ? `${txt} after the meeting starts` : `${txt} later`;
}
