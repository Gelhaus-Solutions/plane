/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useId } from "react";
import type { ReactNode } from "react";

type TSettingsGroupProps = {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
};

/** A titled block of the Mail page. */
export function SettingsGroup({ title, description, actions, children }: TSettingsGroupProps) {
  const titleId = useId();
  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-2">
      <div className="flex min-h-7 items-center gap-2">
        <h3 id={titleId} className="text-body-sm-medium text-primary">
          {title}
        </h3>
        {description && <span className="text-caption-md-regular text-secondary">{description}</span>}
        {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

export function SettingsCard({ children }: { children: ReactNode }) {
  return (
    <div className="divide-y divide-subtle overflow-hidden rounded-[10px] border border-strong bg-surface-2">
      {children}
    </div>
  );
}

export function SettingsRow({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-[52px] flex-col gap-2 px-3.5 py-2.5 md:flex-row md:items-center md:justify-between md:gap-6">
      <div className="min-w-0">
        <div className="text-13 font-medium text-primary">{title}</div>
        {description && <div className="text-caption-md-regular text-secondary">{description}</div>}
      </div>
      <div className="flex flex-wrap items-center gap-2 md:justify-end">{children}</div>
    </div>
  );
}
