/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { EpicOutline } from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
import { cn } from "@plane/utils";
// hooks
import { useEpic } from "@/hooks/store/use-epic";

type TVariant = "list" | "board";

/** A group's name when lists and boards group by epic (r4-13): the epic on an accent tile, "No epic" on a dashed one. */
export function EpicGroupTitle(props: { groupId: string; title: string; variant: TVariant }) {
  const { groupId, title, variant } = props;
  const none = groupId === "None";
  const tile = variant === "board" ? "size-[22px]" : "size-5";
  return (
    <span className="flex min-w-0 items-center gap-2">
      {none ? (
        <span
          className={cn(tile, "shrink-0 rounded-md border-[1.5px] border-dashed border-strong")}
          aria-hidden="true"
        />
      ) : (
        <span
          className={cn(tile, "grid shrink-0 place-items-center rounded-md bg-accent-subtle text-accent-primary")}
          aria-hidden="true"
        >
          <EpicOutline className="size-3" />
        </span>
      )}
      <span className={cn("truncate text-13 font-semibold", none ? "text-secondary" : "text-primary")}>{title}</span>
    </span>
  );
}

/** An epic group's progress: done of all the epic's work items, not only those the view shows. */
export const EpicGroupProgress = observer(function EpicGroupProgress(props: { epicId: string; variant: TVariant }) {
  const { epicId, variant } = props;
  const { t } = useTranslation();
  const { getEpicById } = useEpic();
  const epic = getEpicById(epicId);
  if (!epic) return null;
  const { completed, total } = epic.progress;
  return (
    <span
      className={cn(
        "flex items-center gap-2 text-[11.5px] whitespace-nowrap text-secondary tabular-nums",
        variant === "board" ? "w-full" : "ml-1.5"
      )}
    >
      <span
        className={cn("h-1 overflow-hidden rounded-full bg-layer-3", variant === "board" ? "flex-1" : "w-[90px]")}
        aria-hidden="true"
      >
        <span
          className="block h-full bg-accent-primary"
          style={{ width: `${total ? (completed / total) * 100 : 0}%` }}
        />
      </span>
      {t(variant === "board" ? "epics.grouping.progress" : "epics.progress_aria", { done: completed, total })}
    </span>
  );
});
