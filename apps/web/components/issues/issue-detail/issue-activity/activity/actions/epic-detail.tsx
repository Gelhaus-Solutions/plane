/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { EstimateOutline, LayerStackOutline, LeadOutline } from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
// components
import { IssueActivityBlockComponent } from "./";

export type TEpicDetailActivityField = "lead" | "wave" | "size";

const ICONS = { lead: LeadOutline, wave: LayerStackOutline, size: EstimateOutline };

type TIssueEpicDetailActivity = {
  activityId: string;
  field: TEpicDetailActivityField;
  ends: "top" | "bottom" | undefined;
};

export const IssueEpicDetailActivity = observer(function IssueEpicDetailActivity(props: TIssueEpicDetailActivity) {
  const { activityId, field, ends } = props;
  // hooks
  const { t } = useTranslation();
  const {
    activity: { getActivityById },
  } = useIssueDetail();

  const activity = getActivityById(activityId);

  if (!activity) return <></>;
  const Icon = ICONS[field];
  const value = activity.new_value || activity.old_value;
  return (
    <IssueActivityBlockComponent
      icon={<Icon className="h-3.5 w-3.5 text-secondary" aria-hidden="true" />}
      activityId={activityId}
      ends={ends}
    >
      <>
        {t(activity.new_value ? `epics.activity.${field}_set` : `epics.activity.${field}_removed`)}
        {value && <span className="font-medium text-primary"> {value}</span>}.
      </>
    </IssueActivityBlockComponent>
  );
});
