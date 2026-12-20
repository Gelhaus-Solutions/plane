/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import type { ClipboardEvent, KeyboardEvent, ReactNode } from "react";
import { Shortcut } from "@makeplane/propel/components/shortcut";
import { TextArea } from "@makeplane/propel/components/text-area";
import { splitSubItemTitles } from "./split-titles";

export type SubItemsComposerMode = "single" | "multi";

export type SubItemsComposerLabels = {
  /** Accessible name of the title field. */
  input: string;
  placeholder: string;
  /** Over the lines waiting to be created: "New sub-items, one per line". */
  caption: string;
  /** After ↵ in single mode: "add and keep typing". */
  add: string;
  /** After ⌘V in single mode: "paste a list to add several". */
  paste: string;
  /** After the key that creates every line: "create all". */
  createAll: string;
  /** How many sub-items the composer will create. */
  count: (count: number) => string;
};

export type SubItemsComposerProps = {
  /**
   * `single` (the peek): ↵ creates what is typed and keeps the field open for the next one; a pasted
   * list waits as lines until ↵. `multi` (the detail page): ↵ starts the next line, ⇧↵ creates them
   * all. ⌘↵ creates them all in either mode.
   */
  mode: SubItemsComposerMode;
  /**
   * Creates the sub-items, in order. Resolve with how many were created when it stopped early: the
   * lines after them stay for another try. Throwing keeps every line.
   */
  onSubmit: (titles: string[]) => Promise<number | void> | number | void;
  /** Esc. */
  onCancel: () => void;
  labels: SubItemsComposerLabels;
  /** Drawn before each line: the state new sub-items start in. */
  rowIcon?: ReactNode;
  /** Pickers for what every new sub-item gets (assignee, priority, cycle). */
  properties?: ReactNode;
  autoFocus?: boolean;
  disabled?: boolean;
  className?: string;
};

/** The inline composer under a work item's sub-items (4A, 5A): one title per line, created in one go. */
export function SubItemsComposer(props: SubItemsComposerProps) {
  const {
    mode,
    onSubmit,
    onCancel,
    labels,
    rowIcon,
    properties,
    autoFocus = true,
    disabled = false,
    className,
  } = props;
  // states
  const [lines, setLines] = useState<{ id: number; text: string }[]>([]);
  const [draft, setDraft] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  // refs
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const nextLineId = useRef(0);

  useEffect(() => {
    if (autoFocus) inputRef.current?.focus();
  }, [autoFocus]);

  const titles = [...lines.map((line) => line.text), ...splitSubItemTitles(draft)];
  const toLines = (texts: string[]) => texts.map((text) => ({ id: nextLineId.current++, text }));
  const isBusy = disabled || isSubmitting;

  const commitDraft = () => {
    const next = splitSubItemTitles(draft);
    if (next.length === 0) return;
    setLines((current) => [...current, ...toLines(next)]);
    setDraft("");
  };

  const submit = async () => {
    if (isBusy || titles.length === 0) return;
    setIsSubmitting(true);
    try {
      const created = await onSubmit(titles);
      setLines(
        typeof created === "number" && created < titles.length ? toLines(titles.slice(Math.max(created, 0))) : []
      );
      setDraft("");
    } catch {
      // the lines stay for another try; the caller says what went wrong
    } finally {
      setIsSubmitting(false);
      inputRef.current?.focus();
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onCancel();
      return;
    }
    if (event.key === "Backspace" && draft === "" && lines.length > 0) {
      event.preventDefault();
      setDraft(lines[lines.length - 1].text);
      setLines((current) => current.slice(0, -1));
      return;
    }
    if (event.key !== "Enter") return;
    event.preventDefault();
    event.stopPropagation();
    const createsAll = event.metaKey || event.ctrlKey || (mode === "single" ? !event.shiftKey : event.shiftKey);
    if (createsAll) void submit();
    else commitDraft();
  };

  const handlePaste = (event: ClipboardEvent<HTMLTextAreaElement>) => {
    const text = event.clipboardData.getData("text");
    if (!/[\r\n]/.test(text.trim())) return;
    event.preventDefault();
    const field = event.currentTarget;
    const before = draft.slice(0, field.selectionStart ?? draft.length);
    const after = draft.slice(field.selectionEnd ?? draft.length);
    setLines((current) => [...current, ...toLines(splitSubItemTitles(before + text + after))]);
    setDraft("");
  };

  const showCaption = mode === "multi" || lines.length > 0;
  const createAllKey = mode === "multi" ? "⇧↵" : "↵";

  return (
    <div className={className ? `flex flex-col ${className}` : "flex flex-col"}>
      <div
        className="flex flex-col bg-accent-row px-2.5 py-2 text-13 shadow-[inset_2px_0_0_var(--bg-accent-primary)]"
        aria-busy={isSubmitting}
      >
        {showCaption && (
          <div className="mb-1 text-11 font-medium tracking-wide text-tertiary uppercase">{labels.caption}</div>
        )}
        {lines.length > 0 && (
          <ul className="flex flex-col">
            {lines.map((line) => (
              <li key={line.id} className="flex h-[26px] min-w-0 items-center gap-2">
                {rowIcon}
                <span className="min-w-0 truncate">{line.text}</span>
              </li>
            ))}
          </ul>
        )}
        <div className="flex min-h-[26px] min-w-0 items-center gap-2">
          {rowIcon}
          <TextArea
            ref={inputRef}
            size="md"
            surface="inline"
            autoResize
            rows={1}
            value={draft}
            disabled={isBusy}
            aria-label={labels.input}
            placeholder={labels.placeholder}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
          />
          {mode === "single" && (
            <span className="flex shrink-0 items-center gap-1.5">
              {properties}
              <Shortcut keys="↵" size="sm" />
            </span>
          )}
        </div>
        {mode === "multi" && (
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11.5px] text-tertiary">
            {properties}
            {titles.length > 0 && <span>{labels.count(titles.length)}</span>}
            <span className="flex-1" />
            <Shortcut keys={createAllKey} size="sm" />
            {labels.createAll}
            <Shortcut keys="Esc" size="sm" />
          </div>
        )}
      </div>
      {mode === "single" && (
        <div className="flex h-[30px] items-center gap-1.5 px-2.5 text-[11.5px] text-tertiary">
          {lines.length > 0 ? (
            <>
              <span>{labels.count(titles.length)}</span>
              <span className="flex-1" />
              <Shortcut keys={createAllKey} size="sm" />
              {labels.createAll}
            </>
          ) : (
            <>
              <Shortcut keys="↵" size="sm" />
              {labels.add}
              <span className="ml-1.5 flex">
                <Shortcut keys="⌘V" size="sm" />
              </span>
              {labels.paste}
            </>
          )}
        </div>
      )}
    </div>
  );
}
