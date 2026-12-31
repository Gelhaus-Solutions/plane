/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane helpers
import { ScrollArea } from "@makeplane/propel/components/scroll-area";
// local imports
import { SidebarHeader } from "./sidebar-header";
import { SidebarUserRow } from "./sidebar-user-row";

type TSidebarWrapperProps = {
  children: React.ReactNode;
};

/** The Pulse sidebar: the workspace, search and create on top, the tree in the middle, the user row at the bottom. */
export const SidebarWrapper = observer(function SidebarWrapper(props: TSidebarWrapperProps) {
  const { children } = props;
  return (
    <div className="flex h-full w-full flex-col gap-3.5 py-2.5 pr-2 pl-2.5">
      <SidebarHeader />
      <ScrollArea orientation="vertical">
        <div className="flex flex-col gap-3.5 overflow-x-hidden pb-0.5">{children}</div>
      </ScrollArea>
      <SidebarUserRow />
    </div>
  );
});
