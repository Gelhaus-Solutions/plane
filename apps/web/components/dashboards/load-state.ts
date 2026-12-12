/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** A failed dashboards request: its HTTP status (none when the network failed) and the fields the API sent */
export type TDashboardRequestError = { status?: number; error?: unknown; pql?: unknown };

/** What a dashboards request rejects with: always an object, so a failure without a response still counts as one */
export const toRequestError = (err: unknown): TDashboardRequestError => {
  const response = (err as { response?: { status?: unknown; data?: unknown } } | null | undefined)?.response;
  const body = response?.data;
  const status = typeof response?.status === "number" ? response.status : undefined;
  return { ...(body && typeof body === "object" ? (body as object) : {}), status };
};

const statusOf = (error: unknown) => (error as TDashboardRequestError | null | undefined)?.status;

/** The dashboard is gone or not the viewer's to open; anything else is worth another try */
export const isNotFound = (error: unknown) => statusOf(error) === 403 || statusOf(error) === 404;

/** The API refused a project lens: the dashboard does not count that project */
export const isRefusedLens = (error: unknown) =>
  statusOf(error) === 400 && typeof (error as TDashboardRequestError).error === "string";

/** The numbers to draw: none while the last request failed, so numbers for another period never stand as these */
export const shownData = <T>(data: T | undefined, error: unknown): T | undefined => (error ? undefined : data);
