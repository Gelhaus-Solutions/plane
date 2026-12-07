/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useParams } from "next/navigation";
import useSWR from "swr";
import type { TIssueGroupByOptions } from "@plane/types";
// hooks
import { useEpic } from "@/hooks/store/use-epic";

/**
 * Loads the project's epics when a list or board groups by epic (E11): its groups and their progress. A new
 * refreshKey (the groups' counts) loads them again, so the progress follows items that move between epics.
 */
export const useEpicGroups = (
  groupBy: TIssueGroupByOptions | undefined,
  subGroupBy: TIssueGroupByOptions | undefined,
  refreshKey?: string
) => {
  const { workspaceSlug, projectId } = useParams();
  const { fetchProjectEpics } = useEpic();
  const grouped = groupBy === "epic" || subGroupBy === "epic";

  useSWR(
    grouped && workspaceSlug && projectId
      ? ["EPIC_GROUPS", workspaceSlug.toString(), projectId.toString(), refreshKey]
      : null,
    ([, slug, project]: [string, string, string, string | undefined]) => fetchProjectEpics(slug, project),
    { revalidateIfStale: false, revalidateOnFocus: false }
  );
};
