/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { StateGroupIcon } from "@plane/blocks/icons";
import { SubItemsComposer } from "@plane/blocks/sub-items";
import type { SubItemsComposerMode } from "@plane/blocks/sub-items";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TIssue, TIssuePriorities, TIssueServiceType } from "@plane/types";
import { EIssuesStoreType } from "@plane/types";
// components
import { CycleSelect } from "@/components/dropdowns/cycle/cycle-select";
import { MemberSelect } from "@/components/dropdowns/member/member-select";
import { PrioritySelect } from "@/components/dropdowns/priority/priority-select";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useIssues } from "@/hooks/store/use-issues";
import { useProjectState } from "@/hooks/store/use-project-state";

type Props = {
  workspaceSlug: string;
  projectId: string;
  parentIssueId: string;
  issueServiceType: TIssueServiceType;
  /** `single` in the peek (↵ creates), `multi` on the detail page (one per line, ⇧↵ creates all). */
  mode: SubItemsComposerMode;
  onClose: () => void;
};

/**
 * Creates sub-items inline under a work item (E27, 4A and 5A): one per line, with an assignee and a
 * priority (peek) or cycle (detail page) every new one gets.
 */
export const SubIssuesInlineComposer = observer(function SubIssuesInlineComposer(props: Props) {
  const { workspaceSlug, projectId, parentIssueId, issueServiceType, mode, onClose } = props;
  const { t } = useTranslation();
  // states
  const [assigneeIds, setAssigneeIds] = useState<string[]>([]);
  const [priority, setPriority] = useState<{ value: TIssuePriorities; optionId: string | null } | null>(null);
  const [cycleId, setCycleId] = useState<string | null>(null);
  // store hooks
  const { issues: projectIssues } = useIssues(EIssuesStoreType.PROJECT);
  const { createSubIssues } = useIssueDetail(issueServiceType);
  const { getProjectDefaultStateId, getStateById } = useProjectState();
  // derived values
  const defaultState = getStateById(getProjectDefaultStateId(projectId));

  const handleSubmit = async (titles: string[]): Promise<number> => {
    const createdIds: string[] = [];
    let failed = false;
    for (const name of titles) {
      const payload: Partial<TIssue> = {
        name,
        project_id: projectId,
        parent_id: parentIssueId,
        assignee_ids: assigneeIds,
        ...(priority ? { priority: priority.value, priority_option_id: priority.optionId } : {}),
      };
      try {
        // one at a time, so the sub-items are numbered in the order they were written
        // oxlint-disable-next-line no-await-in-loop
        const created = await projectIssues.createIssue(workspaceSlug, projectId, payload);
        if (created?.id) createdIds.push(created.id);
      } catch {
        failed = true;
        break;
      }
    }

    if (createdIds.length > 0) {
      try {
        if (cycleId) await projectIssues.addIssueToCycle(workspaceSlug, projectId, cycleId, createdIds);
        await createSubIssues(workspaceSlug, projectId, parentIssueId, createdIds);
      } catch {
        failed = true;
      }
    }

    if (failed)
      setToast({
        type: "error",
        title: t("toast.error"),
        message: t("work_item_detail.sub_items_create_failed", { count: titles.length - createdIds.length }),
      });
    return createdIds.length;
  };

  const properties = (
    <>
      <MemberSelect
        projectId={projectId}
        value={assigneeIds}
        onChange={setAssigneeIds}
        placeholder={t("work_item_detail.assignee")}
        multiple
        variant={assigneeIds.length ? "avatar-group-sm" : "pill-sm"}
      />
      {mode === "single" ? (
        <PrioritySelect
          value={priority?.value}
          optionId={priority?.optionId}
          onChange={(value, optionId) => setPriority({ value, optionId })}
          variant="icon-sm"
        />
      ) : (
        <CycleSelect
          projectId={projectId}
          value={cycleId}
          onChange={setCycleId}
          variant="pill-sm"
          placeholder={t("common.cycle")}
        />
      )}
    </>
  );

  return (
    <SubItemsComposer
      mode={mode}
      onSubmit={handleSubmit}
      onCancel={onClose}
      rowIcon={
        <StateGroupIcon
          stateGroup={defaultState?.group ?? "unstarted"}
          color={defaultState?.color}
          className="size-3.5 shrink-0"
        />
      }
      properties={properties}
      labels={{
        input: t("work_item_detail.sub_item_title"),
        placeholder: t("work_item_detail.sub_item_title"),
        caption: t("work_item_detail.new_sub_items"),
        add: t("work_item_detail.composer_add"),
        paste: t("work_item_detail.composer_paste"),
        createAll: t("work_item_detail.composer_create_all"),
        count: (count) => t("work_item_detail.composer_count", { count }),
      }}
    />
  );
});
