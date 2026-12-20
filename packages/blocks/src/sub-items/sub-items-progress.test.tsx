/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SubItemsProgress } from "./sub-items-progress";

describe("SubItemsProgress", () => {
  it("shows done of total with its accessible name", () => {
    render(<SubItemsProgress done={3} total={5} aria-label="3 of 5 sub-items done" />);
    const ring = screen.getByRole("progressbar", { name: "3 of 5 sub-items done" });
    expect(ring.getAttribute("aria-valuenow")).toBe("60");
    expect(ring.parentElement?.textContent).toBe("3/5");
  });

  it("renders nothing without sub-items and never more done than there are", () => {
    const { container } = render(<SubItemsProgress done={0} total={0} aria-label="none" />);
    expect(container.firstChild).toBeNull();
    render(<SubItemsProgress done={9} total={2} aria-label="all done" />);
    expect(screen.getByRole("progressbar", { name: "all done" }).parentElement?.textContent).toBe("2/2");
  });
});
