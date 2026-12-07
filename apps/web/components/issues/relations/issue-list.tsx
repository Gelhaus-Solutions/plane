/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React, { useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { ChevronDownOutline, ChevronUpOutline } from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
import type { TIssue, TIssueServiceType } from "@plane/types";
import { EIssueServiceType } from "@plane/types";
import type { TIssueRelationTypes } from "@plane/types";
// local imports
import { RelationIssueListItem } from "./issue-list-item";

/** One session files several follow-ups in a run: the rest waits behind a button. */
const FOLLOW_UPS_SHOWN = 3;

type Props = {
  workspaceSlug: string;
  issueId: string;
  issueIds: string[];
  relationKey: TIssueRelationTypes;
  handleIssueCrudState: (
    key: "update" | "delete" | "removeRelation",
    issueId: string,
    issue?: TIssue | null,
    relationKey?: TIssueRelationTypes | null,
    relationIssueId?: string | null
  ) => void;
  disabled?: boolean;
  issueServiceType?: TIssueServiceType;
};

export const RelationIssueList = observer(function RelationIssueList(props: Props) {
  const {
    workspaceSlug,
    issueId,
    issueIds,
    relationKey,
    disabled = false,
    handleIssueCrudState,
    issueServiceType = EIssueServiceType.ISSUES,
  } = props;
  const { t } = useTranslation();
  const [isExpanded, setIsExpanded] = useState(false);
  // derived values
  const hiddenCount = relationKey === "discovered" ? Math.max((issueIds?.length ?? 0) - FOLLOW_UPS_SHOWN, 0) : 0;
  const shownIds = hiddenCount > 0 && !isExpanded ? issueIds.slice(0, FOLLOW_UPS_SHOWN) : issueIds;

  return (
    <div className="relative">
      {shownIds &&
        shownIds.length > 0 &&
        shownIds.map((relationIssueId) => (
          <RelationIssueListItem
            key={relationIssueId}
            workspaceSlug={workspaceSlug}
            issueId={issueId}
            relationKey={relationKey}
            relationIssueId={relationIssueId}
            disabled={disabled}
            handleIssueCrudState={handleIssueCrudState}
            issueServiceType={issueServiceType}
          />
        ))}
      {hiddenCount > 0 && (
        <div className="px-1.5 py-[3px]">
          <Button
            variant="ghost"
            size="sm"
            stretch="auto"
            aria-expanded={isExpanded}
            icon={<Icon icon={isExpanded ? ChevronUpOutline : ChevronDownOutline} />}
            label={isExpanded ? t("show_less") : t("work_item_detail.show_more_count", { count: hiddenCount })}
            onClick={() => setIsExpanded((value) => !value)}
          />
        </div>
      )}
    </div>
  );
});
