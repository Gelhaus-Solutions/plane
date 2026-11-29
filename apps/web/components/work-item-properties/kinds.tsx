/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { LucideIcon } from "lucide-react";
import {
  BulletedListOutline,
  CalendarOutline,
  CheckSquareOutline,
  HashOutline,
  LinkOutline,
  ListOutline,
  MailOutline,
  RelationsOutline,
  TextOutline,
  UserOutline,
} from "@makeplane/propel/icons";
// plane imports
import type { ISvgIcons } from "@plane/blocks/icons";
import type { TWorkItemProperty, TWorkItemPropertyPayload } from "@plane/types";
import { cn } from "@plane/utils";

/** The kinds the editor offers (r9-15), each one property type with its relation and multi flags. */
export type TPropertyKind =
  | "text"
  | "number"
  | "option"
  | "multi_option"
  | "date"
  | "boolean"
  | "member"
  | "url"
  | "relation"
  | "email";

export const PROPERTY_KINDS: TPropertyKind[] = [
  "text",
  "number",
  "option",
  "multi_option",
  "date",
  "boolean",
  "member",
  "url",
  "relation",
  "email",
];

export const PROPERTY_KIND_ICONS: Record<TPropertyKind, LucideIcon | React.FC<ISvgIcons>> = {
  text: TextOutline,
  number: HashOutline,
  option: BulletedListOutline,
  multi_option: ListOutline,
  date: CalendarOutline,
  boolean: CheckSquareOutline,
  member: UserOutline,
  url: LinkOutline,
  relation: RelationsOutline,
  email: MailOutline,
};

type TKindFields = Required<Pick<TWorkItemPropertyPayload, "property_type" | "relation_type" | "is_multi">>;

const FIELDS: Record<TPropertyKind, TKindFields> = {
  text: { property_type: "TEXT", relation_type: null, is_multi: false },
  number: { property_type: "DECIMAL", relation_type: null, is_multi: false },
  option: { property_type: "OPTION", relation_type: null, is_multi: false },
  multi_option: { property_type: "OPTION", relation_type: null, is_multi: true },
  date: { property_type: "DATETIME", relation_type: null, is_multi: false },
  boolean: { property_type: "BOOLEAN", relation_type: null, is_multi: false },
  member: { property_type: "RELATION", relation_type: "USER", is_multi: false },
  url: { property_type: "URL", relation_type: null, is_multi: false },
  relation: { property_type: "RELATION", relation_type: "ISSUE", is_multi: false },
  email: { property_type: "EMAIL", relation_type: null, is_multi: false },
};

/** The fields a kind sends. */
export const kindFields = (kind: TPropertyKind): TKindFields => FIELDS[kind];

/** The kind a property is, as the editor names it. */
export const kindOf = (property: Pick<TWorkItemProperty, "property_type" | "relation_type" | "is_multi">) => {
  switch (property.property_type) {
    case "DECIMAL":
      return "number";
    case "OPTION":
      return property.is_multi ? "multi_option" : "option";
    case "DATETIME":
      return "date";
    case "BOOLEAN":
      return "boolean";
    case "RELATION":
      return property.relation_type === "USER" ? "member" : "relation";
    case "URL":
      return "url";
    case "EMAIL":
      return "email";
    default:
      return "text";
  }
};

export const isOptionKind = (kind: TPropertyKind) => kind === "option" || kind === "multi_option";

/** The name PQL takes for a display name, as the server makes it (Django's slugify). */
export const pqlName = (displayName: string) =>
  displayName
    .normalize("NFKD")
    .replace(/[^ -~]/g, "")
    .toLowerCase()
    .replace(/[^\w\s-]/g, "")
    .replace(/[-\s]+/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "");

/** `cf["name"]` in PQL's colours. */
export function PqlName({ name, className }: { name: string; className?: string }) {
  return (
    <code className={cn("font-code text-[11.5px] whitespace-nowrap", className)}>
      <span className="text-syntax-function">cf</span>
      <span className="text-secondary">[</span>
      <span className="text-syntax-value">&quot;{name}&quot;</span>
      <span className="text-secondary">]</span>
    </code>
  );
}
