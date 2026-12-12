/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import { useLocation, useNavigate, useParams as useParamsRR, useSearchParams as useSearchParamsRR } from "react-router";
import { ensureTrailingSlash } from "./helper";

// Whether the address already shows this target: going there again would only restart the same route, and a page
// asking for it on every render would keep interrupting the navigation it is waiting for.
const isShowing = (target: string) => {
  try {
    const url = new URL(target, window.location.href);
    return (
      url.origin === window.location.origin &&
      url.pathname + url.search + url.hash === window.location.pathname + window.location.search + window.location.hash
    );
  } catch {
    return false;
  }
};

export function useRouter() {
  const navigate = useNavigate();
  return useMemo(
    () => ({
      push: (to: string) => {
        // Defer navigation to avoid state updates during render
        setTimeout(() => {
          const target = ensureTrailingSlash(to);
          if (!isShowing(target)) void navigate(target);
        }, 0);
      },
      replace: (to: string) => {
        // Defer navigation to avoid state updates during render
        setTimeout(() => {
          const target = ensureTrailingSlash(to);
          if (!isShowing(target)) void navigate(target, { replace: true });
        }, 0);
      },
      back: () => {
        setTimeout(() => navigate(-1), 0);
      },
      forward: () => {
        setTimeout(() => navigate(1), 0);
      },
      refresh: () => {
        location.reload();
      },
      prefetch: async (_to: string) => {
        // no-op in this shim
      },
    }),
    [navigate]
  );
}

export function usePathname(): string {
  const { pathname } = useLocation();
  return pathname;
}

export function useSearchParams(): URLSearchParams {
  const [searchParams] = useSearchParamsRR();
  return searchParams;
}

export function useParams() {
  return useParamsRR();
}
