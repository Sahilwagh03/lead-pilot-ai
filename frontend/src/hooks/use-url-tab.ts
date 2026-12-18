"use client";

import { useCallback } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

/**
 * Syncs an active tab value with a URL search parameter (defaults to `?tab=`).
 * Validates incoming values against `validTabs` and falls back to `defaultTab`.
 */
export function useUrlTab<T extends string>(
  validTabs: readonly T[],
  defaultTab: T,
  paramName = "tab"
): [T, (nextTab: string) => void] {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const rawTab = searchParams.get(paramName);
  const activeTab: T =
    rawTab && (validTabs as readonly string[]).includes(rawTab)
      ? (rawTab as T)
      : defaultTab;

  const setActiveTab = useCallback(
    (nextTab: string) => {
      if (!(validTabs as readonly string[]).includes(nextTab)) return;
      const params = new URLSearchParams(searchParams.toString());
      if (nextTab === defaultTab) {
        params.delete(paramName);
      } else {
        params.set(paramName, nextTab);
      }
      const qs = params.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [validTabs, defaultTab, paramName, searchParams, router, pathname]
  );

  return [activeTab, setActiveTab];
}
