/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SubItemsComposer } from "./sub-items-composer";
import type { SubItemsComposerMode } from "./sub-items-composer";

const LABELS = {
  input: "Sub-item title",
  placeholder: "Title",
  caption: "New sub-items, one per line",
  add: "add and keep typing",
  paste: "paste a list to add several",
  createAll: "create all",
  count: (count: number) => `${count} sub-items`,
};

function renderComposer(mode: SubItemsComposerMode, onSubmit = vi.fn()) {
  const onCancel = vi.fn();
  render(<SubItemsComposer mode={mode} onSubmit={onSubmit} onCancel={onCancel} labels={LABELS} />);
  const field = screen.getByRole("textbox", { name: "Sub-item title" }) as HTMLTextAreaElement;
  return { field, onSubmit, onCancel };
}

describe("SubItemsComposer, single", () => {
  it("creates what is typed on Enter and keeps the field for the next one", async () => {
    const user = userEvent.setup();
    const { field, onSubmit } = renderComposer("single");
    expect(document.activeElement).toBe(field);

    await user.type(field, "Tokenizer{Enter}");
    expect(onSubmit).toHaveBeenCalledWith(["Tokenizer"]);
    await waitFor(() => expect(field.value).toBe(""));
    expect(document.activeElement).toBe(field);

    await user.type(field, "Parser{Enter}");
    expect(onSubmit).toHaveBeenLastCalledWith(["Parser"]);
  });

  it("holds a pasted list as lines and creates them all on Enter", async () => {
    const user = userEvent.setup();
    const { field, onSubmit } = renderComposer("single");

    await user.click(field);
    await user.paste("- Grammar\n- Compiler\n- Corpus");
    expect(screen.getByText("Grammar")).toBeTruthy();
    expect(screen.getByText("3 sub-items")).toBeTruthy();
    expect(field.value).toBe("");

    await user.type(field, "Docs{Enter}");
    expect(onSubmit).toHaveBeenCalledWith(["Grammar", "Compiler", "Corpus", "Docs"]);
  });

  it("ignores Enter with nothing typed", async () => {
    const user = userEvent.setup();
    const { field, onSubmit } = renderComposer("single");
    await user.type(field, "   {Enter}");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("keeps the lines when creating fails", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockRejectedValue(new Error("nope"));
    const { field } = renderComposer("single", onSubmit);
    await user.type(field, "Stays{Enter}");
    await waitFor(() => expect(field.disabled).toBe(false));
    expect(field.value).toBe("Stays");
  });

  it("keeps only the lines that were not created when creating stops early", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(1);
    const { field } = renderComposer("single", onSubmit);
    await user.click(field);
    await user.paste("One\nTwo\nThree");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(screen.queryByText("One")).toBeNull());
    expect(screen.getByText("Two")).toBeTruthy();
    expect(screen.getByText("Three")).toBeTruthy();
  });

  it("calls onCancel on Escape", async () => {
    const user = userEvent.setup();
    const { field, onCancel } = renderComposer("single");
    await user.type(field, "{Escape}");
    expect(onCancel).toHaveBeenCalledOnce();
  });
});

describe("SubItemsComposer, multi", () => {
  it("starts a new line on Enter and creates them all on Shift+Enter", async () => {
    const user = userEvent.setup();
    const { field, onSubmit } = renderComposer("multi");

    await user.type(field, "Relation function: childOf{Enter}Relation function: linkedTo{Enter}");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByText("2 sub-items")).toBeTruthy();

    await user.type(field, "Relation function: blockedBy{Shift>}{Enter}{/Shift}");
    expect(onSubmit).toHaveBeenCalledWith([
      "Relation function: childOf",
      "Relation function: linkedTo",
      "Relation function: blockedBy",
    ]);
  });

  it("brings the last line back on Backspace in an empty field", async () => {
    const user = userEvent.setup();
    const { field } = renderComposer("multi");
    await user.type(field, "First{Enter}{Backspace}");
    expect(field.value).toBe("First");
  });

  it("creates them all on Cmd+Enter", async () => {
    const user = userEvent.setup();
    const { field, onSubmit } = renderComposer("multi");
    await user.type(field, "One{Enter}Two{Meta>}{Enter}{/Meta}");
    expect(onSubmit).toHaveBeenCalledWith(["One", "Two"]);
  });
});
