import { useId } from "react";

/** Instagram glyph: gradient rounded square with the camera outline. */
export function InstagramLogo({ className = "h-5 w-5" }: { className?: string }) {
  // Unique gradient id per instance: several logos can render on one page.
  const gradientId = `ig-grad-${useId().replace(/:/g, "")}`;
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <defs>
        <radialGradient id={gradientId} cx="30%" cy="107%" r="150%">
          <stop offset="0%" stopColor="#fdf497" />
          <stop offset="5%" stopColor="#fdf497" />
          <stop offset="45%" stopColor="#fd5949" />
          <stop offset="60%" stopColor="#d6249f" />
          <stop offset="90%" stopColor="#285AEB" />
        </radialGradient>
      </defs>
      <rect width="24" height="24" rx="6" fill={`url(#${gradientId})`} />
      <rect
        x="4.75"
        y="4.75"
        width="14.5"
        height="14.5"
        rx="4.25"
        fill="none"
        stroke="#ffffff"
        strokeWidth="1.75"
      />
      <circle cx="12" cy="12" r="3.4" fill="none" stroke="#ffffff" strokeWidth="1.75" />
      <circle cx="16.6" cy="7.4" r="1.05" fill="#ffffff" />
    </svg>
  );
}

/** WhatsApp-style glyph: green circle with a white chat bubble and handset. */
export function WhatsAppLogo({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <circle cx="12" cy="12" r="12" fill="#25D366" />
      <path
        d="M12 5.2a6.8 6.8 0 0 0-5.86 10.25L5.3 18.7l3.33-.82A6.8 6.8 0 1 0 12 5.2Z"
        fill="none"
        stroke="#ffffff"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      <path
        d="M9.6 9.1c.15-.33.3-.34.45-.34h.38c.12 0 .3.04.45.36l.55 1.3c.05.13.03.27-.05.38l-.38.48c-.08.1-.09.24-.02.35.44.73 1.05 1.32 1.8 1.74.11.06.25.05.35-.03l.47-.4a.38.38 0 0 1 .39-.06l1.27.6c.3.14.33.32.32.45-.03.56-.42 1.18-1.1 1.27-.6.08-1.53-.1-2.85-.9-1.2-.73-2.2-1.88-2.5-2.66-.32-.83-.16-1.62.47-2.54Z"
        fill="#ffffff"
      />
    </svg>
  );
}
