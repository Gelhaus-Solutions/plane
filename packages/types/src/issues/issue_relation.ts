/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TAgentSessionLite } from "../agents";
import type { TIssue } from "./issue";

/** A related work item as the relation list sends it. */
export type TIssueRelationIssue = TIssue & {
  /** On `discovered_from`: when the origin was linked. */
  linked_at?: string;
  /** On `discovered`: the agent session that filed the follow-up. */
  filed_by_session?: TAgentSessionLite | null;
};

export type TIssueRelation = Record<TIssueRelationTypes, TIssueRelationIssue[]>;

export type TIssueRelationMap = {
  [issue_id: string]: Record<TIssueRelationTypes, string[]>;
};

export type TIssueRelationIdMap = Record<TIssueRelationTypes, string[]>;

export type TIssueRelationTypes =
  | "blocking"
  | "blocked_by"
  | "duplicate"
  | "relates_to"
  | "discovered_from"
  | "discovered";
