"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { TabsList, TabsTrigger } from "@/components/ui/tabs";

export interface ResponsiveTabItem {
  value: string;
  label: string;
  icon?: React.ReactNode;
}

interface ResponsiveTabsListProps {
  items: readonly ResponsiveTabItem[];
  value: string;
  onValueChange: (value: string) => void;
  className?: string;
  listClassName?: string;
  triggerClassName?: string;
  selectClassName?: string;
  ariaLabel?: string;
}

/**
 * Renders a full-width Select dropdown on mobile (`< md`) and standard
 * shadcn TabsList + TabsTrigger on desktop (`>= md`).
 * Must be rendered inside a controlled `<Tabs value={value} onValueChange={onValueChange}>`.
 */
export function ResponsiveTabsList({
  items,
  value,
  onValueChange,
  className,
  listClassName,
  triggerClassName,
  selectClassName,
  ariaLabel = "Select section",
}: ResponsiveTabsListProps) {
  return (
    <div className={cn("w-full", className)}>
      {/* Mobile: Select dropdown */}
      <div className="md:hidden">
        <Select value={value} onValueChange={onValueChange}>
          <SelectTrigger
            aria-label={ariaLabel}
            className={cn("w-full bg-background", selectClassName)}
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent position="popper">
            {items.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.icon}
                <span>{item.label}</span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* Desktop: Standard shadcn Tabs */}
      <TabsList className={cn("hidden md:inline-flex", listClassName)}>
        {items.map((item) => (
          <TabsTrigger
            key={item.value}
            value={item.value}
            className={cn(item.icon && "gap-2", triggerClassName)}
          >
            {item.icon}
            <span>{item.label}</span>
          </TabsTrigger>
        ))}
      </TabsList>
    </div>
  );
}
