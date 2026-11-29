/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { action, makeObservable, observable, runInAction } from "mobx";
import type { TWorkItemProperty, TWorkItemPropertyPayload, TWorkItemPropertyValue } from "@plane/types";
// services
import { WorkItemPropertyService } from "@/services/work-item-property.service";

export interface IWorkItemPropertyStore {
  /** The workspace's properties by slug, in order. */
  propertiesMap: Record<string, TWorkItemProperty[]>;
  /** Property values by work item id and then property id, as far as they are loaded. */
  valuesMap: Record<string, Record<string, TWorkItemPropertyValue>>;
  getProperties: (workspaceSlug: string) => TWorkItemProperty[] | undefined;
  /** Asks once per workspace, however many screens want them at the same time. */
  fetchProperties: (workspaceSlug: string, force?: boolean) => Promise<TWorkItemProperty[]>;
  createProperty: (workspaceSlug: string, data: TWorkItemPropertyPayload) => Promise<TWorkItemProperty>;
  updateProperty: (workspaceSlug: string, id: string, data: TWorkItemPropertyPayload) => Promise<TWorkItemProperty>;
  deleteProperty: (workspaceSlug: string, id: string) => Promise<void>;
  getItemValues: (issueId: string) => Record<string, TWorkItemPropertyValue> | undefined;
  fetchItemValues: (workspaceSlug: string, projectId: string, issueId: string) => Promise<void>;
  /** Sets a value at once and reverts it if the server refuses; throws the server's error. */
  setItemValue: (
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    propertyId: string,
    value: TWorkItemPropertyValue
  ) => Promise<void>;
  /** The list-column values (D49) of the work items a list or board shows. */
  fetchListValues: (workspaceSlug: string, issueIds: string[]) => Promise<void>;
}

/** A workspace's properties (D39) and their values on work items, for settings, the detail and peek, and lists. */
export class WorkItemPropertyStore implements IWorkItemPropertyStore {
  propertiesMap: Record<string, TWorkItemProperty[]> = {};
  valuesMap: Record<string, Record<string, TWorkItemPropertyValue>> = {};
  private inFlight: Record<string, Promise<TWorkItemProperty[]> | undefined> = {};
  private service = new WorkItemPropertyService();

  constructor() {
    makeObservable(this, {
      propertiesMap: observable,
      valuesMap: observable,
      fetchProperties: action,
      createProperty: action,
      updateProperty: action,
      deleteProperty: action,
      fetchItemValues: action,
      setItemValue: action,
      fetchListValues: action,
    });
  }

  getProperties = (workspaceSlug: string) => this.propertiesMap[workspaceSlug];

  fetchProperties = (workspaceSlug: string, force = false) => {
    if (!force && this.propertiesMap[workspaceSlug]) return Promise.resolve(this.propertiesMap[workspaceSlug]);
    const pending = this.inFlight[workspaceSlug];
    if (pending) return pending;
    const request = this.service
      .list(workspaceSlug)
      .then((properties) => {
        runInAction(() => {
          this.propertiesMap[workspaceSlug] = properties;
        });
        return properties;
      })
      .finally(() => {
        this.inFlight[workspaceSlug] = undefined;
      });
    this.inFlight[workspaceSlug] = request;
    return request;
  };

  // a change can reorder the list and move counts, so the list is asked again after each
  createProperty = async (workspaceSlug: string, data: TWorkItemPropertyPayload) => {
    const property = await this.service.create(workspaceSlug, data);
    await this.fetchProperties(workspaceSlug, true);
    return property;
  };

  updateProperty = async (workspaceSlug: string, id: string, data: TWorkItemPropertyPayload) => {
    const property = await this.service.update(workspaceSlug, id, data);
    await this.fetchProperties(workspaceSlug, true);
    return property;
  };

  deleteProperty = async (workspaceSlug: string, id: string) => {
    await this.service.remove(workspaceSlug, id);
    await this.fetchProperties(workspaceSlug, true);
  };

  getItemValues = (issueId: string) => this.valuesMap[issueId];

  fetchItemValues = async (workspaceSlug: string, projectId: string, issueId: string) => {
    const values = await this.service.itemValues(workspaceSlug, projectId, issueId);
    runInAction(() => {
      this.valuesMap[issueId] = values;
    });
  };

  setItemValue = async (
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    propertyId: string,
    value: TWorkItemPropertyValue
  ) => {
    const before = this.valuesMap[issueId]?.[propertyId] ?? null;
    runInAction(() => {
      this.valuesMap[issueId] = { ...this.valuesMap[issueId], [propertyId]: value };
    });
    try {
      const saved = await this.service.setItemValue(workspaceSlug, projectId, issueId, propertyId, value);
      runInAction(() => {
        this.valuesMap[issueId] = { ...this.valuesMap[issueId], [propertyId]: saved };
      });
    } catch (error) {
      runInAction(() => {
        this.valuesMap[issueId] = { ...this.valuesMap[issueId], [propertyId]: before };
      });
      throw error;
    }
  };

  fetchListValues = async (workspaceSlug: string, issueIds: string[]) => {
    if (!issueIds.length) return;
    const values = await this.service.listValues(workspaceSlug, issueIds);
    runInAction(() => {
      // an item the answer leaves out has no list-column value; what the detail loaded stays
      for (const issueId of issueIds) this.valuesMap[issueId] = { ...this.valuesMap[issueId], ...values[issueId] };
    });
  };
}
