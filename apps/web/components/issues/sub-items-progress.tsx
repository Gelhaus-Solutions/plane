/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane imports
import { SubItemsProgress } from "@plane/blocks/sub-items";
import { useTranslation } from "@plane/i18n";
import type { TIssue } from "@plane/types";
import { EIssueServiceType } from "@plane/types";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useProjectState } from "@/hooks/store/use-project-state";

type Props = {
  issue: TIssue;
  isEpic?: boolean;
  className?: string;
};

/**
 * The ring and "done/total" of a work item's sub-items (E27). Once the sub-items are loaded (a row
 * was expanded, the item was opened) they are counted from their states, so the ring follows every
 * change; until then it shows the count the list came with.
 */
export const WorkItemSubItemsProgress = observer(function WorkItemSubItemsProgress(props: Props) {
  const { issue, isEpic = false, className } = props;
  const { t } = useTranslation();
  const {
    subIssues: { subIssuesByIssueId },
    issue: { getIssueById },
  } = useIssueDetail(isEpic ? EIssueServiceType.EPICS : EIssueServiceType.ISSUES);
  const { getStateById } = useProjectState();

  const loadedIds = subIssuesByIssueId(issue.id);
  const total = loadedIds ? loadedIds.length : (issue.sub_issues_count ?? 0);
  const done = loadedIds
    ? loadedIds.filter((id) => {
        const stateId = getIssueById(id)?.state_id;
        return !!stateId && getStateById(stateId)?.group === "completed";
      }).length
    : (issue.completed_sub_issues_count ?? 0);

  return (
    <SubItemsProgress
      done={done}
      total={total}
      aria-label={t("work_item_detail.sub_items_done", { done, total })}
      className={className}
    />
  );
});
