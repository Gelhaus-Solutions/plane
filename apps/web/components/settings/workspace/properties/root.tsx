/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import {
  AddOutline,
  ArrowDownOutline,
  ArrowUpOutline,
  DeleteOutline,
  EditOutline,
  GripOutline,
  LockOutline,
  MoreHorizontalOutline,
} from "@makeplane/propel/icons";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TWorkItemProperty } from "@plane/types";
import { cn } from "@plane/utils";
// components
import { SettingsBox, SettingsRow } from "@/components/settings/group";
import { SettingsHeading } from "@/components/settings/heading";
import { PROPERTY_KIND_ICONS, PqlName, isOptionKind, kindOf } from "@/components/work-item-properties/kinds";
// hooks
import { useWorkItemProperty } from "@/hooks/store/use-work-item-property";
import { useUserPermissions } from "@/hooks/store/user";
// local imports
import { PropertyEditorDialog } from "./editor-dialog";

const K = "workspace_settings.settings.properties";

const ROW =
  "grid grid-cols-[16px_minmax(0,1fr)_24px] items-center gap-x-3 px-3.5 md:grid-cols-[16px_minmax(0,1fr)_170px_110px_80px_100px_24px]";

/** The sequence that puts a property at `index` among `others`. */
const sequenceAt = (others: TWorkItemProperty[], index: number) => {
  const before = others[index - 1];
  const after = others[index];
  if (before && after) return (before.sequence + after.sequence) / 2;
  if (before) return before.sequence + 10000;
  if (after) return after.sequence - 10000;
  return 65535;
};

/** A fixed setting of "Where they show" (D49): information, nothing to switch. */
function FixedTag({ label, locked = false }: { label: string; locked?: boolean }) {
  return (
    <span className="inline-flex h-5 items-center gap-1 rounded-md border border-strong px-1.5 text-11 text-secondary">
      {locked && <LockOutline className="size-3" aria-hidden="true" />}
      {label}
    </span>
  );
}

type Props = { workspaceSlug: string };

/** Workspace settings, Properties (D39, r15-02): fields of the workspace's own on every work item. */
export const PropertiesSettingsRoot = observer(function PropertiesSettingsRoot({ workspaceSlug }: Props) {
  const { t } = useTranslation();
  const { getProperties, fetchProperties, updateProperty, deleteProperty } = useWorkItemProperty();
  const { allowPermissions } = useUserPermissions();
  const [failed, setFailed] = useState(false);
  // the editor: a property, "new", or closed
  const [editing, setEditing] = useState<TWorkItemProperty | "new" | null>(null);
  const [deleting, setDeleting] = useState<TWorkItemProperty | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);

  const properties = getProperties(workspaceSlug);
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE, workspaceSlug);

  // asked again on every visit, so the counts are current
  useEffect(() => {
    fetchProperties(workspaceSlug, true)
      .then(() => setFailed(false))
      .catch(() => setFailed(true));
  }, [fetchProperties, workspaceSlug]);

  /** Moves a property to `index` among the others: by dragging its handle, or Move up and Move down in its menu. */
  const move = async (id: string, index: number) => {
    if (!properties) return;
    const others = properties.filter((property) => property.id !== id);
    try {
      await updateProperty(workspaceSlug, id, { sequence: sequenceAt(others, index) });
    } catch {
      setToast({ type: "error", title: t(`${K}.failed`) });
    }
  };

  const drop = (targetId: string) => {
    const from = properties?.findIndex((property) => property.id === dragging) ?? -1;
    const target = properties?.findIndex((property) => property.id === targetId) ?? -1;
    setDragging(null);
    setOver(null);
    if (!dragging || from < 0 || target < 0 || from === target) return;
    // dragged down it lands after the row it is dropped on, dragged up before it: either way at the row's index
    void move(dragging, target);
  };

  const remove = async (property: TWorkItemProperty) => {
    try {
      await deleteProperty(workspaceSlug, property.id);
      setToast({ type: "success", title: t(`${K}.deleted`) });
    } catch {
      setToast({ type: "error", title: t(`${K}.failed`) });
    } finally {
      setDeleting(null);
    }
  };

  const hintOf = (property: TWorkItemProperty) =>
    isOptionKind(kindOf(property)) && property.options.length
      ? property.options.map((option) => option.name).join(", ")
      : property.description;

  const draggedIndex = properties?.findIndex((property) => property.id === dragging) ?? -1;

  return (
    <div className="flex w-full flex-col gap-6">
      <SettingsHeading title={t(`${K}.title`)} description={t(`${K}.description`)} />

      {failed && !properties ? (
        <p className="text-13 text-secondary">{t(`${K}.load_failed`)}</p>
      ) : !properties ? (
        <div className="flex flex-col gap-2">
          {[0, 1, 2].map((index) => (
            <div key={index} className="h-12 animate-pulse rounded-lg bg-layer-2" />
          ))}
        </div>
      ) : (
        <>
          <section className="flex flex-col gap-2">
            <div className="flex items-center gap-2 text-13 font-semibold text-primary">
              {t(`${K}.list_title`)}
              <span className="font-normal text-12 text-secondary">
                {t(`${K}.count`, { count: properties.length })}
              </span>
              {isAdmin && (
                <button
                  type="button"
                  onClick={() => setEditing("new")}
                  className="ml-auto flex h-7 items-center gap-1.5 rounded-md px-2 text-13 font-medium text-primary outline-none hover:bg-layer-1-hover focus-visible:ring-2 focus-visible:ring-accent-strong"
                >
                  <AddOutline className="size-3.5" />
                  {t(`${K}.new`)}
                </button>
              )}
            </div>
            <SettingsBox>
              <div
                className={cn(
                  ROW,
                  "h-[30px] border-b border-strong bg-surface-1 text-[11.5px] font-medium text-secondary"
                )}
              >
                <span />
                <span>{t(`${K}.column_property`)}</span>
                <span className="hidden md:block">{t(`${K}.column_pql`)}</span>
                <span className="hidden md:block">{t(`${K}.column_kind`)}</span>
                <span className="hidden md:block">{t(`${K}.column_used`)}</span>
                <span className="hidden md:block">{t(`${K}.column_shown`)}</span>
                <span />
              </div>
              {properties.length === 0 && (
                <p className="px-3.5 py-4 text-13 text-secondary">{t(isAdmin ? `${K}.empty_admin` : `${K}.empty`)}</p>
              )}
              {properties.map((property, index) => {
                const kind = kindOf(property);
                const Icon = PROPERTY_KIND_ICONS[kind];
                const target = over === property.id && draggedIndex >= 0 && draggedIndex !== index;
                const hint = hintOf(property);
                return (
                  <div
                    key={property.id}
                    data-property-row
                    onDragOver={(event) => {
                      if (!dragging) return;
                      event.preventDefault();
                      event.dataTransfer.dropEffect = "move";
                      if (over !== property.id) setOver(property.id);
                    }}
                    onDrop={(event) => {
                      event.preventDefault();
                      drop(property.id);
                    }}
                    className={cn(
                      ROW,
                      "relative min-h-[50px] border-b border-subtle py-1.5 text-13 last:border-b-0 hover:bg-layer-1-hover",
                      dragging === property.id && "opacity-50",
                      !property.is_active && "opacity-60",
                      target &&
                        "before:absolute before:inset-x-0 before:h-0.5 before:bg-accent-primary before:content-['']",
                      target && (draggedIndex < index ? "before:bottom-0" : "before:top-0")
                    )}
                  >
                    {isAdmin ? (
                      <button
                        type="button"
                        draggable
                        aria-label={t(`${K}.drag`, { name: property.display_name })}
                        title={t(`${K}.drag`, { name: property.display_name })}
                        onDragStart={(event) => {
                          event.dataTransfer.effectAllowed = "move";
                          event.dataTransfer.setData("text/plain", property.id);
                          const row = event.currentTarget.closest("[data-property-row]");
                          if (row) event.dataTransfer.setDragImage(row, 16, 25);
                          setDragging(property.id);
                        }}
                        onDragEnd={() => {
                          setDragging(null);
                          setOver(null);
                        }}
                        className="grid size-4 cursor-grab place-items-center rounded text-tertiary outline-none hover:text-primary focus-visible:ring-2 focus-visible:ring-accent-strong active:cursor-grabbing"
                      >
                        <GripOutline className="size-3" />
                      </button>
                    ) : (
                      <span />
                    )}
                    <span className="flex min-w-0 items-center gap-2">
                      <Icon className="size-3.5 shrink-0 text-secondary" aria-hidden="true" />
                      <span className="flex min-w-0 flex-col gap-0.5">
                        {isAdmin ? (
                          <button
                            type="button"
                            onClick={() => setEditing(property)}
                            className="truncate rounded-sm text-left font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-accent-strong"
                          >
                            {property.display_name}
                          </button>
                        ) : (
                          <span className="truncate font-medium text-primary">{property.display_name}</span>
                        )}
                        {hint && <span className="truncate text-12 text-secondary">{hint}</span>}
                      </span>
                    </span>
                    <span className="hidden min-w-0 truncate md:block">
                      <PqlName name={property.name} />
                    </span>
                    <span className="hidden md:block">
                      <span className="inline-flex h-5 items-center rounded-md border border-strong px-1.5 text-11 text-secondary">
                        {t(`${K}.kinds.${kind}`)}
                      </span>
                    </span>
                    <span className="hidden text-12 text-secondary tabular-nums md:block">
                      {t(`${K}.items`, { count: property.issue_count })}
                    </span>
                    <span className="hidden text-12 text-secondary md:block">
                      {t(property.shown_as === "list" ? `${K}.shown_list` : `${K}.shown_detail`)}
                    </span>
                    {isAdmin ? (
                      <Menu>
                        <MenuTrigger
                          render={
                            <button
                              type="button"
                              aria-label={t(`${K}.menu`, { name: property.display_name })}
                              className="grid size-6 place-items-center rounded-md text-secondary outline-none hover:bg-layer-1-hover hover:text-primary focus-visible:ring-2 focus-visible:ring-accent-strong"
                            >
                              <MoreHorizontalOutline className="size-3.5" />
                            </button>
                          }
                        />
                        <MenuContent side="bottom" align="end">
                          <MenuItem
                            icon={<EditOutline />}
                            label={t(`${K}.edit`)}
                            onClick={() => setEditing(property)}
                          />
                          {index > 0 && (
                            <MenuItem
                              icon={<ArrowUpOutline />}
                              label={t(`${K}.move_up`)}
                              onClick={() => void move(property.id, index - 1)}
                            />
                          )}
                          {index < properties.length - 1 && (
                            <MenuItem
                              icon={<ArrowDownOutline />}
                              label={t(`${K}.move_down`)}
                              onClick={() => void move(property.id, index + 1)}
                            />
                          )}
                          <MenuItem
                            icon={<DeleteOutline />}
                            label={t(`${K}.delete`)}
                            onClick={() => setDeleting(property)}
                          />
                        </MenuContent>
                      </Menu>
                    ) : (
                      <span />
                    )}
                  </div>
                );
              })}
            </SettingsBox>
            {!isAdmin && <p className="px-1 text-12 text-tertiary">{t(`${K}.admins_only`)}</p>}
          </section>

          <section className="flex flex-col gap-2">
            <div className="text-13 font-semibold text-primary">{t(`${K}.where_title`)}</div>
            <SettingsBox>
              <SettingsRow
                title={t(`${K}.where_items`)}
                description={t(`${K}.where_items_hint`)}
                control={<FixedTag label={t(`${K}.where_items_tag`)} locked />}
              />
              <SettingsRow
                title={t(`${K}.where_detail`)}
                description={t(`${K}.where_detail_hint`)}
                control={<FixedTag label={t(`${K}.where_on`)} />}
              />
              <SettingsRow
                title={t(`${K}.where_list`)}
                description={t(`${K}.where_list_hint`)}
                control={<FixedTag label={t(`${K}.where_on`)} />}
              />
              <SettingsRow
                title="PQL"
                description={t(`${K}.where_pql_hint`)}
                control={<FixedTag label={t(`${K}.where_always`)} locked />}
              />
              <SettingsRow
                title={t(`${K}.where_agents`)}
                description={t(`${K}.where_agents_hint`)}
                control={<FixedTag label={t(`${K}.where_on`)} />}
              />
            </SettingsBox>
          </section>
        </>
      )}

      {editing && isAdmin && (
        <PropertyEditorDialog
          workspaceSlug={workspaceSlug}
          property={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}

      {deleting && (
        <ConfirmDialog
          isOpen
          isSubmitting={false}
          title={t(`${K}.delete_confirm.title`, { name: deleting.display_name })}
          content={t(`${K}.delete_confirm.content`, { count: deleting.issue_count })}
          handleClose={() => setDeleting(null)}
          handleSubmit={() => remove(deleting)}
        />
      )}
    </div>
  );
});
