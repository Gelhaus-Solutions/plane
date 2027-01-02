/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

export type TInstanceEmailConfigurationKeys =
  | "EMAIL_HOST"
  | "EMAIL_PORT"
  | "EMAIL_HOST_USER"
  | "EMAIL_HOST_PASSWORD"
  | "EMAIL_USE_TLS"
  | "EMAIL_USE_SSL"
  | "EMAIL_FROM"
  | "ENABLE_SMTP";

export type TEmailDeliveryStatus = "sending" | "retrying" | "sent" | "failed";

export interface IEmailDelivery {
  id: string;
  kind: string;
  recipient: string;
  subject: string;
  status: TEmailDeliveryStatus;
  attempts: number;
  last_error: string;
  /** The last error as one line, such as "550 mailbox unavailable" */
  reason: string;
  sent_at: string | null;
  created_at: string;
  recipient_user: { display_name: string; avatar_url: string | null } | null;
}

export interface IEmailDeliveryLog {
  configured: boolean;
  sender: string;
  retention_days: number;
  max_tries: number;
  retry_window_seconds: number;
  last_24_hours: Record<TEmailDeliveryStatus, number>;
  median_seconds: number | null;
  last_failure: string | null;
  /** Rows in the whole log per status, within the chosen kind */
  totals: Record<TEmailDeliveryStatus, number>;
  kinds: string[];
  last_test: { status: TEmailDeliveryStatus; created_at: string; reason: string } | null;
  results: IEmailDelivery[];
  /** Pass as `before` for the next page; null on the last one */
  next_before: string | null;
}

export type TEmailDeliveryFilters = {
  status?: TEmailDeliveryStatus;
  kind?: string;
  before?: string;
};
