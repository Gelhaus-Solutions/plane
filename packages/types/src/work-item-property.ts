/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** The kinds a workspace property takes (D39); a relation names a member or a work item. */
export type TWorkItemPropertyType =
  | "TEXT"
  | "DECIMAL"
  | "OPTION"
  | "DATETIME"
  | "BOOLEAN"
  | "RELATION"
  | "URL"
  | "EMAIL";

export type TWorkItemPropertyRelation = "USER" | "ISSUE";

/** Where a property shows (D49): a list column in every list and board, or the detail and peek only. */
export type TWorkItemPropertyShownAs = "list" | "detail";

export type TWorkItemPropertyOption = {
  id: string;
  name: string;
  color: string;
  description: string;
  is_default: boolean;
  sequence: number;
};

/** A workspace property on every work item (D39), with how many items carry a value. */
export type TWorkItemProperty = {
  id: string;
  display_name: string;
  /** The name PQL takes in `cf["..."]`, made from the display name. */
  name: string;
  /** The hint shown under the field and sent to agents. */
  description: string;
  property_type: TWorkItemPropertyType;
  relation_type: TWorkItemPropertyRelation | null;
  is_multi: boolean;
  is_required: boolean;
  is_active: boolean;
  shown_as: TWorkItemPropertyShownAs;
  sequence: number;
  options: TWorkItemPropertyOption[];
  issue_count: number;
  created_at: string;
  updated_at: string;
};

/** What a create or an edit sends: the property's fields and its options in order (an option without id is new). */
export type TWorkItemPropertyPayload = Partial<
  Pick<
    TWorkItemProperty,
    "display_name" | "description" | "property_type" | "relation_type" | "is_multi" | "shown_as" | "sequence"
  >
> & { options?: { id?: string; name: string; color?: string }[] };

/**
 * A property's value on a work item: text, a number, a date (YYYY-MM-DD), true or false, an option, member or work
 * item id, a list of them for a property that takes several, or null.
 */
export type TWorkItemPropertyValue = string | number | boolean | string[] | null;
