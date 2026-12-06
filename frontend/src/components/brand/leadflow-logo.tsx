import * as React from "react";
import { cn } from "cn";

interface LeadFlowLogoProps {
  className?: string;
  size?: number;
  variant?: "gradient" | "white" | "current";
}

/**
 * Pure vector SVG brand mark for LeadFlow AI:
 * rounded hexagon with circular cutout and centered 4-point star.
 */
export function LeadFlowLogo({
  className,
  size = 32,
  variant = "gradient",
}: LeadFlowLogoProps) {
  const uid = React.useId().replace(/:/g, "");
  const fillVal =
    variant === "gradient"
      ? `url(#lf-mark-${uid})`
      : variant === "white"
        ? "#FFFFFF"
        : "currentColor";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={cn("shrink-0", className)}
      aria-label="LeadFlow AI"
    >
      {variant === "gradient" && (
        <defs>
          <linearGradient
            id={`lf-mark-${uid}`}
            x1="12%"
            y1="10%"
            x2="88%"
            y2="90%"
          >
            <stop offset="0%" stopColor="#3B9EFF" />
            <stop offset="50%" stopColor="#0062FF" />
            <stop offset="100%" stopColor="#003BB5" />
          </linearGradient>
        </defs>
      )}

      {/* Rounded hexagon with centered circular cutout */}
      <path
        fillRule="evenodd"
        clipRule="evenodd"
        d="M44.5 11.2 Q50 8 55.5 11.2 L80.5 25.6 Q86 28.8 86 35.2 L86 64.8 Q86 71.2 80.5 74.4 L55.5 88.8 Q50 92 44.5 88.8 L19.5 74.4 Q14 71.2 14 64.8 L14 35.2 Q14 28.8 19.5 25.6 Z M50 27.5 A22.5 22.5 0 1 0 50 72.5 A22.5 22.5 0 1 0 50 27.5 Z"
        fill={fillVal}
      />

      {/* Centered 4-point star */}
      <path
        d="M50 33.5 C52 44 56 48 66.5 50 C56 52 52 56 50 66.5 C48 56 44 52 33.5 50 C44 48 48 44 50 33.5 Z"
        fill={fillVal}
      />
    </svg>
  );
}
