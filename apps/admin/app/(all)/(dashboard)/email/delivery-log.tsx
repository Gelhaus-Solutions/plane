/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Avatar } from "@makeplane/propel/components/avatar";
import { Button } from "@makeplane/propel/components/button";
import { Menu, MenuContent, MenuRadioGroup, MenuRadioItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@makeplane/propel/components/table";
import { Tab, Tabs, TabsList, TabsPanel } from "@makeplane/propel/components/tabs";
import { Skeleton } from "@plane/blocks/skeleton";
import type { IEmailDelivery, IEmailDeliveryLog, TEmailDeliveryStatus } from "@plane/types";
import { cn, getFileURL } from "@plane/utils";
// local
import { deliveryResult, deliveryTries, duration, kindLabel, mailTime } from "./mail-format";
import { SettingsGroup } from "./settings-group";
import type { TStatusFilter, useDeliveryLog } from "./use-delivery-log";

const STATUS_STYLES: Record<TEmailDeliveryStatus, { label: string; dot: string; text: string }> = {
  sending: { label: "Sending", dot: "bg-layer-3", text: "text-secondary" },
  retrying: { label: "Retrying", dot: "bg-warning-primary", text: "text-warning-primary" },
  sent: { label: "Sent", dot: "bg-success-primary", text: "text-secondary" },
  failed: { label: "Failed", dot: "bg-danger-primary", text: "text-danger-primary" },
};

function DeliveryCounts({ log }: { log: IEmailDeliveryLog }) {
  const { last_24_hours: counts, median_seconds: median, last_failure: failure } = log;
  const code = failure?.match(/^\d{3}\b/)?.[0];
  const tiles = [
    { label: "Sent, 24 hours", value: counts.sent, hint: median === null ? "" : `median ${duration(median)}` },
    { label: "Retrying", value: counts.retrying, hint: "", tone: "text-warning-primary" },
    {
      label: "Failed",
      value: counts.failed,
      hint: counts.failed === 0 ? "" : code ? `final, ${code}` : "final",
      tone: "text-danger-primary",
    },
    { label: "Sending", value: counts.sending, hint: counts.sending === 0 ? "nothing waits" : "" },
  ];

  return (
    <dl className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
      {tiles.map((tile) => (
        <div key={tile.label} className="rounded-[10px] border border-strong bg-surface-2 px-3.5 py-3">
          <dt className="text-caption-md-regular text-secondary">{tile.label}</dt>
          <dd className="text-h4-semibold text-primary">{tile.value}</dd>
          <dd className={cn("min-h-4 text-caption-sm-regular", tile.tone ?? "text-tertiary")}>{tile.hint}</dd>
        </div>
      ))}
    </dl>
  );
}

function Recipient({ row }: { row: IEmailDelivery }) {
  const person = row.recipient_user;
  if (!person) return <span className="font-mono text-caption-sm-regular text-secondary">{row.recipient}</span>;
  return (
    <span className="flex items-center gap-1.5 text-caption-md-regular text-secondary">
      <Avatar
        alt=""
        fallback={person.display_name.charAt(0).toUpperCase()}
        src={getFileURL(person.avatar_url ?? "")}
        size="2xs"
      />
      {person.display_name}
    </span>
  );
}

function DeliveryTable({ rows, maxTries }: { rows: IEmailDelivery[]; maxTries: number }) {
  return (
    <Table variant="table">
      <TableHeader>
        <TableRow>
          <TableHead label="Status" visuallyHidden pinned="none" />
          <TableHead label="Time" pinned="none" />
          <TableHead label="Mail" pinned="none" />
          <TableHead label="Result" pinned="none" />
          <TableHead label="Tries" visuallyHidden pinned="none" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id}>
            <TableCell padding="cell">
              <span className={cn("block size-2 rounded-full", STATUS_STYLES[row.status].dot)} aria-hidden="true" />
              <span className="sr-only">{STATUS_STYLES[row.status].label}</span>
            </TableCell>
            <TableCell padding="cell">
              <time dateTime={row.created_at} className="text-secondary">
                {mailTime(row.created_at)}
              </time>
            </TableCell>
            <TableCell padding="cell">
              <div className="flex flex-col py-0.5">
                <span className="text-primary">{kindLabel(row.kind)}</span>
                <Recipient row={row} />
              </div>
            </TableCell>
            <TableCell padding="cell">
              <span className={STATUS_STYLES[row.status].text}>{deliveryResult(row)}</span>
            </TableCell>
            <TableCell padding="cell">
              <span className="text-secondary">{deliveryTries(row, maxTries)}</span>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

type TDeliveryLogProps = {
  delivery: ReturnType<typeof useDeliveryLog>;
  status: TStatusFilter;
  kind: string;
  onStatusChange: (status: TStatusFilter) => void;
  onKindChange: (kind: string) => void;
};

export function DeliveryLog(props: TDeliveryLogProps) {
  const { delivery, status, kind, onStatusChange, onKindChange } = props;
  const { log, rows, error, hasMore, isLoadingMore, loadMore, reload } = delivery;

  if (!log) {
    if (!error) {
      return (
        <Skeleton className="space-y-3">
          <Skeleton.Item height="80px" width="100%" />
          <Skeleton.Item height="200px" width="100%" />
        </Skeleton>
      );
    }
    return (
      <div role="alert" className="flex items-center gap-3 text-body-xs-regular text-danger-primary">
        Could not load the delivery log.
        <Button variant="secondary" size="sm" stretch="auto" onClick={reload} label="Try again" />
      </div>
    );
  }

  return (
    <>
      <DeliveryCounts log={log} />
      <SettingsGroup title="Delivery log" description={`one row per mail, ${log.retention_days} days`}>
        <Tabs variant="contained" value={status} onValueChange={(value) => onStatusChange(value as TStatusFilter)}>
          <div className="flex flex-wrap items-center gap-2 pb-2">
            <TabsList aria-label="Status">
              <Tab value="all" label="All" />
              <Tab value="failed" label={`Failed ${log.totals.failed}`} />
              <Tab value="retrying" label={`Retrying ${log.totals.retrying}`} />
              <Tab value="sent" label="Sent" />
            </TabsList>
            <Menu>
              <MenuTrigger
                render={
                  <Button
                    variant="secondary"
                    size="sm"
                    stretch="auto"
                    label={`Kind: ${kind ? kindLabel(kind) : "any"}`}
                  />
                }
              />
              <MenuContent side="bottom" align="start">
                <MenuRadioGroup value={kind} onValueChange={(value: string) => onKindChange(value)}>
                  <MenuRadioItem value="" label="Any" closeOnClick />
                  {log.kinds.map((option) => (
                    <MenuRadioItem key={option} value={option} label={kindLabel(option)} closeOnClick />
                  ))}
                </MenuRadioGroup>
              </MenuContent>
            </Menu>
            <span className="ml-auto text-caption-md-regular text-tertiary">
              Bodies are not kept: they hold sign-in codes and links
            </span>
          </div>
          <TabsPanel value={status}>
            {rows.length > 0 ? (
              <DeliveryTable rows={rows} maxTries={log.max_tries} />
            ) : (
              <p className="rounded-[10px] border border-strong px-3.5 py-6 text-center text-body-xs-regular text-tertiary">
                No mail
              </p>
            )}
          </TabsPanel>
        </Tabs>
        {hasMore && (
          <div className="flex justify-center">
            <Button
              variant="ghost"
              size="md"
              stretch="auto"
              onClick={loadMore}
              loading={isLoadingMore}
              label="Load more"
            />
          </div>
        )}
      </SettingsGroup>
    </>
  );
}
