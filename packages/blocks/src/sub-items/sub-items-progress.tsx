/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { cn } from "@plane/utils";
import { ProgressRing } from "../progress/progress-ring";

export type SubItemsProgressProps = {
  /** Sub-items in a completed state. */
  done: number;
  /** All sub-items. Nothing renders when there are none. */
  total: number;
  /** Accessible name, e.g. "2 of 5 sub-items done". */
  "aria-label": string;
  className?: string;
};

/** A small ring and "done/total": how far a parent's sub-items are, on list rows, sheet cells and board cards. */
export function SubItemsProgress(props: SubItemsProgressProps) {
  const { done, total, "aria-label": ariaLabel, className } = props;
  if (total <= 0) return null;
  const shown = Math.min(Math.max(done, 0), total);

  return (
    <span className={cn("flex shrink-0 items-center gap-1 text-[11.5px] text-secondary tabular-nums", className)}>
      <ProgressRing
        value={(shown / total) * 100}
        size={12}
        strokeWidth={2}
        arcClassName="stroke-(--bg-accent-primary)"
        aria-label={ariaLabel}
      />
      <span aria-hidden="true">
        {shown}/{total}
      </span>
    </span>
  );
}
