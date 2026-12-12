/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import { isNotFound, isRefusedLens, shownData, toRequestError } from "./load-state";

describe("toRequestError", () => {
  it("still fails when the network does: no response, or an empty body", () => {
    expect(toRequestError({ message: "Network Error" })).toEqual({ status: undefined });
    expect(toRequestError(undefined)).toEqual({ status: undefined });
    expect(toRequestError({ response: { status: 502, data: "" } })).toEqual({ status: 502 });
  });

  it("keeps what the API said for the readers of error and pql", () => {
    const pql = { message: "Unknown field", position: 0 };
    expect(toRequestError({ response: { status: 400, data: { pql } } })).toEqual({ status: 400, pql });
  });
});

describe("isNotFound", () => {
  it("is a missing dashboard or one that is not yours, never a server error", () => {
    expect(isNotFound({ status: 404, error: "Dashboard not found" })).toBe(true);
    expect(isNotFound({ status: 403 })).toBe(true);
    expect(isNotFound({ status: 500, error: "Something went wrong please try again later" })).toBe(false);
    expect(isNotFound({ status: undefined })).toBe(false);
  });
});

describe("isRefusedLens", () => {
  it("is the API's 400 for a project the dashboard does not count, never a server error", () => {
    expect(isRefusedLens({ status: 400, error: "This dashboard does not count that project" })).toBe(true);
    expect(isRefusedLens({ status: 500, error: "Something went wrong please try again later" })).toBe(false);
  });
});

describe("shownData", () => {
  it("draws no numbers from an earlier request once a reload failed", () => {
    const sixWeeks = { widgets: {} };
    expect(shownData(sixWeeks, { status: 500 })).toBeUndefined();
    expect(shownData(sixWeeks, undefined)).toBe(sixWeeks);
  });
});
