/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import { SUB_ITEM_TITLE_MAX_LENGTH, splitSubItemTitles } from "./split-titles";

describe("splitSubItemTitles", () => {
  it("gives one title per non-empty line, trimmed", () => {
    expect(splitSubItemTitles("  Grammar \n\n Compiler\r\nCorpus\rDocs  ")).toEqual([
      "Grammar",
      "Compiler",
      "Corpus",
      "Docs",
    ]);
  });

  it("drops the markers of a pasted list", () => {
    expect(splitSubItemTitles("- one\n* two\n• three\n1. four\n2) five\n- [ ] six\n[x] seven")).toEqual([
      "one",
      "two",
      "three",
      "four",
      "five",
      "six",
      "seven",
    ]);
  });

  it("keeps numbers and dashes that are part of the title", () => {
    expect(splitSubItemTitles("2026 roadmap\n-not a marker\nv1.2 release")).toEqual([
      "2026 roadmap",
      "-not a marker",
      "v1.2 release",
    ]);
  });

  it("cuts a title to what a work item name holds", () => {
    const [title] = splitSubItemTitles("x".repeat(SUB_ITEM_TITLE_MAX_LENGTH + 20));
    expect(title).toHaveLength(SUB_ITEM_TITLE_MAX_LENGTH);
  });

  it("gives nothing for blank text", () => {
    expect(splitSubItemTitles(" \n \n")).toEqual([]);
  });
});
