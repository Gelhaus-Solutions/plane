/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** A work item name's longest length, as the API stores it. */
export const SUB_ITEM_TITLE_MAX_LENGTH = 255;

// "- ", "* ", "+ ", "• ", "1. ", "1) ", "[ ] ", "[x] " and "- [ ] " at the start of a pasted line
const LIST_MARKER = /^(?:[-*+•]\s+)?(?:\d+[.)]\s+)?(?:\[[ xX]?\]\s+)?/;

/**
 * One title per non-empty line: list markers and surrounding space are dropped, and a title longer
 * than a work item name may be is cut to fit.
 */
export function splitSubItemTitles(text: string): string[] {
  return text
    .split(/\r\n|\r|\n/)
    .map((line) => line.trim().replace(LIST_MARKER, "").trim().slice(0, SUB_ITEM_TITLE_MAX_LENGTH))
    .filter((line) => line.length > 0);
}
