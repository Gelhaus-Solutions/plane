/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { AddOutline, CloseOutline, CodeOutline, GripOutline } from "@makeplane/propel/icons";
// plane imports
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TWorkItemProperty, TWorkItemPropertyShownAs } from "@plane/types";
import { cn } from "@plane/utils";
// components
import { Segmented } from "@/components/analytics/charts/cards";
import {
  PROPERTY_KINDS,
  PROPERTY_KIND_ICONS,
  PqlName,
  isOptionKind,
  kindFields,
  kindOf,
  pqlName,
} from "@/components/work-item-properties/kinds";
import type { TPropertyKind } from "@/components/work-item-properties/kinds";
// hooks
import { useWorkItemProperty } from "@/hooks/store/use-work-item-property";
const K = "workspace_settings.settings.properties";

// the priorities page's swatches: red, orange, green, blue, purple and grey
const COLOURS = ["#E5484D", "#F5A524", "#30A46C", "#3E63DD", "#8E4EC6", "#80838D"];

type TOptionDraft = { key: string; id?: string; name: string; color: string };

let draftKeys = 0;
const nextKey = () => {
  draftKeys += 1;
  return `option-${draftKeys}`;
};

type Props = {
  workspaceSlug: string;
  /** The property to edit, or null for a new one. */
  property: TWorkItemProperty | null;
  onClose: () => void;
};

/** The property editor (r9-15): name, kind, options in order, where it shows, and the hint for people and agents. */
export const PropertyEditorDialog = observer(function PropertyEditorDialog(props: Props) {
  const { workspaceSlug, property, onClose } = props;
  const { t } = useTranslation();
  const { createProperty, updateProperty } = useWorkItemProperty();
  const nameRef = useRef<HTMLInputElement>(null);
  const [name, setName] = useState(property?.display_name ?? "");
  const [kind, setKind] = useState<TPropertyKind>(property ? kindOf(property) : "option");
  const [options, setOptions] = useState<TOptionDraft[]>(
    property?.options.map((option) => ({ key: option.id, id: option.id, name: option.name, color: option.color })) ?? [
      { key: nextKey(), name: "", color: COLOURS[0] },
    ]
  );
  const [shownAs, setShownAs] = useState<TWorkItemPropertyShownAs>(property?.shown_as ?? "detail");
  const [hint, setHint] = useState(property?.description ?? "");
  const [saving, setSaving] = useState(false);
  const [draggedKey, setDraggedKey] = useState<string | null>(null);

  useEffect(() => {
    nameRef.current?.focus();
  }, []);

  const original = property ? kindOf(property) : null;
  // items carry values: the kind stays, but for between one option and several
  const kindLocked = !!property && property.issue_count > 0;
  const kindAllowed = (next: TPropertyKind) =>
    !kindLocked || next === original || (isOptionKind(next) && isOptionKind(original ?? "text"));

  const named = options.filter((option) => option.name.trim());
  const canSave = !!name.trim() && (!isOptionKind(kind) || named.length > 0) && !saving;

  const save = async () => {
    if (!canSave) return;
    setSaving(true);
    const payload = {
      display_name: name.trim(),
      description: hint.trim(),
      shown_as: shownAs,
      ...kindFields(kind),
      ...(isOptionKind(kind)
        ? { options: named.map((option) => ({ id: option.id, name: option.name.trim(), color: option.color })) }
        : {}),
    };
    try {
      if (property) await updateProperty(workspaceSlug, property.id, payload);
      else await createProperty(workspaceSlug, payload);
      setToast({ type: "success", title: t(property ? `${K}.saved` : `${K}.created`) });
      onClose();
    } catch (error) {
      const message = error as { error?: string; is_multi?: string; property_type?: string } | undefined;
      const title = message?.error?.includes("already exists")
        ? t(`${K}.taken`)
        : message?.is_multi || message?.property_type
          ? t(`${K}.kind_stays`)
          : t(`${K}.failed`);
      setToast({ type: "error", title });
      setSaving(false);
    }
  };

  const setOption = (key: string, fields: Partial<TOptionDraft>) =>
    setOptions((current) => current.map((option) => (option.key === key ? { ...option, ...fields } : option)));

  const moveOption = (key: string, targetKey: string) =>
    setOptions((current) => {
      const from = current.findIndex((option) => option.key === key);
      const to = current.findIndex((option) => option.key === targetKey);
      if (from < 0 || to < 0 || from === to) return current;
      const next = [...current];
      const [moved] = next.splice(from, 1);
      next.splice(to, 0, moved);
      return next;
    });

  const slug = pqlName(name) || "name";
  const example = named.slice(0, 2).map((option) => `"${option.name.trim()}"`);

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !saving) onClose();
      }}
    >
      <DialogContent
        size="sm"
        data-prevent-outside-click
        onKeyDown={(event) => {
          // ⌘↵ saves, as the frame's button shows
          if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
          event.preventDefault();
          void save();
        }}
      >
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{t(property ? `${K}.editor_title` : `${K}.new`)}</DialogTitle>
              <DialogDescription>{property ? property.display_name : t(`${K}.editor_new`)}</DialogDescription>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            <div className="flex flex-col gap-4 pb-1">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1.5">
                  <span className="text-12 font-medium text-secondary">{t(`${K}.name`)}</span>
                  <input
                    ref={nameRef}
                    value={name}
                    maxLength={255}
                    onChange={(event) => setName(event.target.value)}
                    placeholder={t(`${K}.name_placeholder`)}
                    className="h-[30px] rounded-md border border-strong bg-layer-1 px-2.5 text-13 text-primary shadow-e1 outline-none placeholder:text-placeholder focus:border-accent-strong"
                  />
                </label>
                <div className="flex flex-col gap-1.5">
                  <span className="text-12 font-medium text-secondary">{t(`${K}.pql_name`)}</span>
                  <span className="flex h-[30px] items-center rounded-md border border-subtle bg-layer-2 px-2.5">
                    <PqlName name={slug} />
                  </span>
                </div>
              </div>

              <div className="flex flex-col gap-1.5">
                <span id="property-kind-label" className="text-12 font-medium text-secondary">
                  {t(`${K}.kind`)}
                </span>
                <div role="radiogroup" aria-labelledby="property-kind-label" className="flex flex-wrap gap-1">
                  {PROPERTY_KINDS.map((option) => {
                    const Icon = PROPERTY_KIND_ICONS[option];
                    const allowed = kindAllowed(option);
                    return (
                      <button
                        key={option}
                        type="button"
                        role="radio"
                        aria-checked={kind === option}
                        disabled={!allowed}
                        onClick={() => setKind(option)}
                        className={cn(
                          "flex h-7 items-center gap-1.5 rounded-md px-2 text-12 text-secondary outline-none hover:bg-layer-1-hover hover:text-primary focus-visible:ring-2 focus-visible:ring-accent-strong disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent",
                          kind === option &&
                            "bg-layer-1-selected font-medium text-primary ring-1 ring-(--border-strong)"
                        )}
                      >
                        <Icon className="size-3.5" aria-hidden="true" />
                        {t(`${K}.kinds.${option}`)}
                      </button>
                    );
                  })}
                </div>
                <span className="text-12 text-tertiary">
                  {t(kindLocked ? `${K}.kind_locked` : `${K}.kind_hint`, { count: property?.issue_count ?? 0 })}
                </span>
              </div>

              {isOptionKind(kind) && (
                <div className="flex flex-col gap-1.5">
                  <span className="text-12 font-medium text-secondary">{t(`${K}.options`)}</span>
                  <div className="flex flex-col">
                    {options.map((option, index) => (
                      <div
                        key={option.key}
                        onDragOver={(event) => {
                          if (!draggedKey) return;
                          event.preventDefault();
                          if (draggedKey !== option.key) moveOption(draggedKey, option.key);
                        }}
                        className={cn(
                          "grid h-9 grid-cols-[16px_20px_minmax(0,1fr)_24px] items-center gap-2 border-b border-subtle",
                          draggedKey === option.key && "opacity-50"
                        )}
                      >
                        <button
                          type="button"
                          draggable
                          aria-label={t(`${K}.option_drag`, { name: option.name || index + 1 })}
                          onDragStart={(event) => {
                            event.dataTransfer.effectAllowed = "move";
                            event.dataTransfer.setData("text/plain", option.key);
                            setDraggedKey(option.key);
                          }}
                          onDragEnd={() => setDraggedKey(null)}
                          className="grid size-4 cursor-grab place-items-center rounded text-tertiary outline-none hover:text-primary focus-visible:ring-2 focus-visible:ring-accent-strong"
                        >
                          <GripOutline className="size-3" />
                        </button>
                        <button
                          type="button"
                          aria-label={t(`${K}.option_colour`, { name: option.name || index + 1 })}
                          title={t(`${K}.option_colour`, { name: option.name || index + 1 })}
                          onClick={() =>
                            setOption(option.key, {
                              color: COLOURS[(COLOURS.indexOf(option.color) + 1) % COLOURS.length],
                            })
                          }
                          className="grid size-5 place-items-center rounded outline-none focus-visible:ring-2 focus-visible:ring-accent-strong"
                        >
                          <span className="size-2.5 rounded-full" style={{ background: option.color || COLOURS[5] }} />
                        </button>
                        <input
                          value={option.name}
                          maxLength={255}
                          onChange={(event) => setOption(option.key, { name: event.target.value })}
                          onKeyDown={(event) => {
                            if (event.key !== "Enter" || event.metaKey || event.ctrlKey) return;
                            event.preventDefault();
                            setOptions((current) => [
                              ...current,
                              { key: nextKey(), name: "", color: COLOURS[current.length % COLOURS.length] },
                            ]);
                          }}
                          placeholder={t(`${K}.option_placeholder`)}
                          aria-label={t(`${K}.option_name`, { index: index + 1 })}
                          className="h-7 min-w-0 rounded-md bg-transparent px-1.5 text-13 text-primary outline-none placeholder:text-placeholder focus:bg-layer-1"
                        />
                        <button
                          type="button"
                          aria-label={t(`${K}.option_remove`, { name: option.name || index + 1 })}
                          onClick={() => setOptions((current) => current.filter((entry) => entry.key !== option.key))}
                          className="grid size-6 place-items-center rounded-md text-tertiary outline-none hover:bg-layer-1-hover hover:text-primary focus-visible:ring-2 focus-visible:ring-accent-strong"
                        >
                          <CloseOutline className="size-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setOptions((current) => [
                        ...current,
                        { key: nextKey(), name: "", color: COLOURS[current.length % COLOURS.length] },
                      ])
                    }
                    className="flex h-7 w-fit items-center gap-1.5 rounded-md px-2 text-12 font-medium text-primary outline-none hover:bg-layer-1-hover focus-visible:ring-2 focus-visible:ring-accent-strong"
                  >
                    <AddOutline className="size-3.5" />
                    {t(`${K}.option_add`)}
                  </button>
                  {property && property.issue_count > 0 && (
                    <span className="text-12 text-tertiary">{t(`${K}.option_remove_hint`)}</span>
                  )}
                </div>
              )}

              <div className="flex flex-col gap-1.5">
                <span className="text-12 font-medium text-secondary">{t(`${K}.show`)}</span>
                <div className="flex flex-wrap items-center gap-3">
                  <Segmented
                    label={t(`${K}.show`)}
                    value={shownAs}
                    onChange={setShownAs}
                    options={[
                      { value: "list", label: t(`${K}.show_list`) },
                      { value: "detail", label: t(`${K}.show_detail`) },
                    ]}
                  />
                  <span className="text-12 text-tertiary">
                    {t(shownAs === "list" ? `${K}.show_list_hint` : `${K}.show_detail_hint`)}
                  </span>
                </div>
              </div>

              <label className="flex flex-col gap-1.5">
                <span className="text-12 font-medium text-secondary">{t(`${K}.hint`)}</span>
                <input
                  value={hint}
                  onChange={(event) => setHint(event.target.value)}
                  placeholder={t(`${K}.hint_placeholder`)}
                  className="h-[30px] rounded-md border border-strong bg-layer-1 px-2.5 text-13 text-primary shadow-e1 outline-none placeholder:text-placeholder focus:border-accent-strong"
                />
                <span className="text-12 text-tertiary">{t(`${K}.hint_note`)}</span>
              </label>

              {isOptionKind(kind) && example.length > 0 && (
                <p className="flex items-center gap-2 text-12 text-secondary">
                  <CodeOutline className="size-3.5 shrink-0" aria-hidden="true" />
                  <span>
                    {t(`${K}.filter_with`)}{" "}
                    <code className="font-code text-primary">
                      cf[&quot;{slug}&quot;] in ({example.join(", ")})
                    </code>
                  </span>
                </p>
              )}
            </div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="secondary" size="sm" stretch="auto" label={t(`${K}.cancel`)} onClick={onClose} />
          <Button
            variant="primary"
            size="sm"
            stretch="auto"
            label={t(property ? `${K}.save` : `${K}.add`)}
            disabled={!canSave}
            loading={saving}
            onClick={() => void save()}
          />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
});
