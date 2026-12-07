/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { CloseOutline, TrendUpOutline } from "@makeplane/propel/icons";
// plane imports
import { StateGroupIcon } from "@plane/blocks/icons";
import { ControlLink } from "@plane/blocks/layout";
import { useTranslation } from "@plane/i18n";
import { calculateTimeAgo, cn, generateWorkItemLink } from "@plane/utils";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useProject } from "@/hooks/store/use-project";
import { useProjectState } from "@/hooks/store/use-project-state";
import useIssuePeekOverviewRedirection from "@/hooks/use-issue-peek-overview-redirection";
import { usePlatformOS } from "@/hooks/use-platform-os";

type TOriginRow = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  originId: string;
  isFirst: boolean;
  linkedAt: string | undefined;
  disabled: boolean;
};

const OriginRow = observer(function OriginRow(props: TOriginRow) {
  const { workspaceSlug, projectId, issueId, originId, isFirst, linkedAt, disabled } = props;
  // plane hooks
  const { t } = useTranslation();
  // store hooks
  const {
    issue: { getIssueById },
    removeRelation,
  } = useIssueDetail();
  const { getProjectById } = useProject();
  const { getStateById } = useProjectState();
  const { isMobile } = usePlatformOS();
  // derived values
  const origin = getIssueById(originId);
  const { handleRedirection } = useIssuePeekOverviewRedirection(!!origin?.is_epic);

  if (!origin?.project_id) return null;

  const identifier = `${getProjectById(origin.project_id)?.identifier}-${origin.sequence_id}`;
  const state = origin.state_id ? getStateById(origin.state_id) : undefined;
  const workItemLink = generateWorkItemLink({
    workspaceSlug,
    projectId: origin.project_id,
    issueId: origin.id,
    projectIdentifier: getProjectById(origin.project_id)?.identifier,
    sequenceId: origin.sequence_id,
    isEpic: origin.is_epic,
  });

  // as the relation rows open: epics in a new tab, the rest in the peek
  const handleOpen = () => {
    if (origin.is_epic) window.open(workItemLink, "_blank");
    else handleRedirection(workspaceSlug, origin, isMobile);
  };

  return (
    <div className="flex min-h-9 items-center gap-2 pr-1.5 pl-[11px]">
      <TrendUpOutline className={cn("size-3.5 shrink-0 text-accent-primary", !isFirst && "invisible")} aria-hidden />
      <span className={cn("w-[104px] shrink-0 text-secondary", !isFirst && "invisible")}>
        {t("issue.relation.discovered_from")}
      </span>
      <ControlLink
        href={workItemLink}
        onClick={handleOpen}
        aria-label={[identifier, origin.name, state?.name].filter(Boolean).join(", ")}
        className="flex min-h-6 min-w-0 flex-1 items-center gap-1.5 text-primary hover:text-accent-primary"
      >
        <StateGroupIcon stateGroup={state?.group ?? "backlog"} color={state?.color} className="size-3.5 shrink-0" />
        <span className="shrink-0 font-code text-[11.5px] text-secondary">{identifier}</span>
        <span className="min-w-0 truncate">{origin.name}</span>
      </ControlLink>
      {linkedAt && <span className="text-[11.5px] whitespace-nowrap text-tertiary">{calculateTimeAgo(linkedAt)}</span>}
      {!disabled && (
        <IconButton
          variant="ghost"
          size="sm"
          aria-label={`${t("common.actions.remove_relation")}: ${identifier}`}
          icon={<Icon icon={CloseOutline} />}
          // a refused removal refetches the relations, which brings the row back
          onClick={() =>
            void removeRelation(workspaceSlug, projectId, issueId, "discovered_from", originId).catch((error) =>
              console.error(error)
            )
          }
        />
      )}
    </div>
  );
});

type Props = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled: boolean;
};

/** Where this work item was discovered from, read with its description. */
export const IssueOriginLine = observer(function IssueOriginLine(props: Props) {
  const { workspaceSlug, projectId, issueId, disabled } = props;
  // plane hooks
  const { t } = useTranslation();
  // store hooks
  const { relation } = useIssueDetail();
  // derived values
  const originIds = relation.getRelationByIssueIdRelationType(issueId, "discovered_from");

  if (!originIds?.length) return null;

  return (
    <section
      aria-label={t("issue.relation.discovered_from")}
      className="shrink-0 rounded-[10px] border border-strong text-[12.5px]"
    >
      {originIds.map((originId, index) => (
        <OriginRow
          key={originId}
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          issueId={issueId}
          originId={originId}
          isFirst={index === 0}
          linkedAt={originIds.length === 1 ? relation.linkedAtMap[issueId]?.[originId] : undefined}
          disabled={disabled}
        />
      ))}
    </section>
  );
});
