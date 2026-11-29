/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TWorkItemProperty, TWorkItemPropertyPayload, TWorkItemPropertyValue } from "@plane/types";
import { APIService } from "@/services/api.service";

/** A workspace's properties (D39) and their values on work items: everyone reads them, admins edit the properties. */
export class WorkItemPropertyService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async list(workspaceSlug: string): Promise<TWorkItemProperty[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/work-item-properties/`)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async create(workspaceSlug: string, data: TWorkItemPropertyPayload): Promise<TWorkItemProperty> {
    return this.post(`/api/workspaces/${workspaceSlug}/work-item-properties/`, data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async update(workspaceSlug: string, id: string, data: TWorkItemPropertyPayload): Promise<TWorkItemProperty> {
    return this.patch(`/api/workspaces/${workspaceSlug}/work-item-properties/${id}/`, data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async remove(workspaceSlug: string, id: string): Promise<void> {
    return this.delete(`/api/workspaces/${workspaceSlug}/work-item-properties/${id}/`)
      .then(() => undefined)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  /** Every active property's value on one work item, keyed by property id: the properties box. */
  async itemValues(
    workspaceSlug: string,
    projectId: string,
    issueId: string
  ): Promise<Record<string, TWorkItemPropertyValue>> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/issues/${issueId}/properties/`)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  /** Replaces one property's value on a work item; null or [] clears it. Returns the value as read back. */
  async setItemValue(
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    propertyId: string,
    value: TWorkItemPropertyValue
  ): Promise<TWorkItemPropertyValue> {
    return this.put(
      `/api/workspaces/${workspaceSlug}/projects/${projectId}/issues/${issueId}/properties/${propertyId}/`,
      { value }
    )
      .then((response) => response?.data?.value ?? null)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  /** The list-column properties' values (D49) on the work items named, keyed by work item and then property id. */
  async listValues(
    workspaceSlug: string,
    issueIds: string[]
  ): Promise<Record<string, Record<string, TWorkItemPropertyValue>>> {
    return this.get(`/api/workspaces/${workspaceSlug}/work-item-property-values/`, {
      params: { issues: issueIds.join(",") },
    })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }
}
