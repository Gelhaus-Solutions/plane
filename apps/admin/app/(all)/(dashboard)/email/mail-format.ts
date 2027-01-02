/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { IEmailDelivery } from "@plane/types";
import { renderFormattedDate, renderFormattedTime } from "@plane/utils";

const KIND_LABELS: Record<string, string> = {
  test: "Test mail",
  magic_code: "Sign-in code",
  password_reset: "Password reset",
  email_change_code: "Email change code",
  email_changed: "Email changed",
  workspace_invitation: "Workspace invitation",
  project_invitation: "Project invitation",
  project_addition: "Added to a project",
  work_item_updates: "Work item updates",
  webhook_deactivated: "Webhook turned off",
  user_activated: "Account turned on",
  user_deactivated: "Account turned off",
  analytics_export: "Analytics export",
};

export function kindLabel(kind: string): string {
  const words = kind.replaceAll("_", " ");
  return KIND_LABELS[kind] ?? words.charAt(0).toUpperCase() + words.slice(1);
}

/** The time of day, with the date for anything before today. */
export function mailTime(value: string): string {
  const time = renderFormattedTime(value);
  const isToday = new Date(value).toDateString() === new Date().toDateString();
  return isToday ? time : `${renderFormattedDate(value, "d MMM")}, ${time}`;
}

export function duration(seconds: number): string {
  if (seconds < 10) return `${seconds.toFixed(1)} s`;
  if (seconds < 120) return `${Math.round(seconds)} s`;
  return `${Math.round(seconds / 60)} min`;
}

export function deliveryResult(row: IEmailDelivery): string {
  if (row.status === "sending") return "sending";
  if (row.status !== "sent") return row.reason;
  if (row.attempts > 1) return `sent after ${row.attempts} tries`;
  if (!row.sent_at) return "sent";
  return `sent in ${duration((Date.parse(row.sent_at) - Date.parse(row.created_at)) / 1000)}`;
}

export function deliveryTries(row: IEmailDelivery, maxTries: number): string {
  if (row.status === "retrying") return `tries ${row.attempts} of ${maxTries}`;
  // A final failure used every try it had
  if (row.status === "failed") return `tries ${row.attempts} of ${row.attempts}`;
  return `tries ${row.attempts}`;
}
