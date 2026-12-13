/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWRInfinite from "swr/infinite";
import { InstanceService } from "@plane/services";
import type { IEmailDeliveryLog, TEmailDeliveryStatus } from "@plane/types";

const instanceService = new InstanceService();

export type TStatusFilter = "all" | Exclude<TEmailDeliveryStatus, "sending">;

/** The delivery log page by page, refreshed so a broken server shows within a minute. */
export function useDeliveryLog(status: TStatusFilter, kind: string) {
  const { data, error, size, setSize, mutate } = useSWRInfinite(
    (index, previous: IEmailDeliveryLog | null) => {
      if (previous && !previous.next_before) return null;
      return ["INSTANCE_EMAIL_DELIVERIES", status, kind, index === 0 ? "" : (previous?.next_before ?? "")];
    },
    ([, byStatus, byKind, before]) =>
      instanceService.emailDeliveries({
        status: byStatus === "all" ? undefined : (byStatus as TEmailDeliveryStatus),
        kind: byKind || undefined,
        before: before || undefined,
      }),
    { refreshInterval: 30_000, keepPreviousData: true }
  );

  const first = data?.[0];
  return {
    log: first,
    rows: data?.flatMap((page) => page.results) ?? [],
    error,
    hasMore: Boolean(data?.[data.length - 1]?.next_before),
    isLoadingMore: size > (data?.length ?? 0),
    loadMore: () => setSize(size + 1),
    reload: () => mutate(),
  };
}
