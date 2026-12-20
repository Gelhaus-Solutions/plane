/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { AddOutline } from "@makeplane/propel/icons";
// plane imports
import { Row } from "@plane/blocks/layout";
import { useTranslation } from "@plane/i18n";
import type { IIssueDisplayProperties } from "@plane/types";
import { EIssueServiceType } from "@plane/types";
// components
import { SubIssuesInlineComposer } from "@/components/issues/issue-detail-widgets/sub-issues/inline-composer";
// local imports
import { getListColumns } from "./columns";

type Props = {
  parentIssueId: string;
  projectId: string;
  displayProperties: IIssueDisplayProperties | undefined;
  /** The sub-items' indent, so the row lines up with them. */
  spacingLeft: number;
};

/** "Add sub-item" under an expanded parent's sub-items (2A); it opens the inline composer in its place. */
export const SubItemAddRow = observer(function SubItemAddRow(props: Props) {
  const { parentIssueId, projectId, displayProperties, spacingLeft } = props;
  const { t } = useTranslation();
  const { workspaceSlug } = useParams();
  // states
  const [isOpen, setIsOpen] = useState(false);
  // derived values
  const columns = getListColumns(displayProperties);
  // select, then priority and ID when shown, then the title (grid lines count from 1)
  const titleColumn = 2 + Number(columns.priority) + Number(columns.id);

  if (!workspaceSlug) return null;

  return (
    <Row
      className="grid items-center gap-x-2.5 border-b border-subtle pr-[18px] pl-3 text-[12.5px]"
      style={{ gridTemplateColumns: columns.template }}
    >
      <span style={{ gridColumn: `${titleColumn} / -1`, paddingLeft: spacingLeft }}>
        {isOpen ? (
          <SubIssuesInlineComposer
            workspaceSlug={workspaceSlug.toString()}
            projectId={projectId}
            parentIssueId={parentIssueId}
            issueServiceType={EIssueServiceType.ISSUES}
            mode="single"
            onClose={() => setIsOpen(false)}
          />
        ) : (
          <button
            type="button"
            className="flex h-8 items-center gap-2 text-tertiary transition-colors hover:text-secondary"
            onClick={() => setIsOpen(true)}
          >
            <AddOutline className="size-3.5" aria-hidden="true" />
            {t("work_item_detail.add_sub_item")}
          </button>
        )}
      </span>
    </Row>
  );
});
