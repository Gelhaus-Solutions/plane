/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { usePathname } from "next/navigation";
// plane imports
import { SIDEBAR_WIDTH } from "@plane/constants";
import { useLocalStorage } from "@plane/hooks";
import { useTranslation } from "@plane/i18n";
import { cn } from "@plane/utils";
// components
import { ResizableSidebar } from "@/components/sidebar/resizable-sidebar";
// hooks
import { useAppTheme } from "@/hooks/store/use-app-theme";
import useSize from "@/hooks/use-window-size";
import { isPhoneWidth } from "@/store/theme.store";
// local imports
import { ExtendedAppSidebar } from "./extended-sidebar";
import { AppSidebar } from "./sidebar";

export const ProjectAppSidebar = observer(function ProjectAppSidebar() {
  // store hooks
  const {
    sidebarCollapsed,
    toggleSidebar,
    sidebarPeek,
    toggleSidebarPeek,
    isExtendedSidebarOpened,
    isAnySidebarDropdownOpen,
  } = useAppTheme();
  const { storedValue, setValue } = useLocalStorage("sidebarWidth", SIDEBAR_WIDTH);
  // states
  const [sidebarWidth, setSidebarWidth] = useState<number>(storedValue ?? SIDEBAR_WIDTH);
  // derived values
  const isAnyExtendedSidebarOpen = isExtendedSidebarOpened;

  const pathname = usePathname();
  const { t } = useTranslation();
  const [windowWidth] = useSize();
  const isPhone = windowWidth < 768;
  const isOpenOverPage = isPhone && !sidebarCollapsed;

  // handlers
  const handleWidthChange = (width: number) => setValue(width);

  // at phone width a chosen page closes it
  useEffect(() => {
    if (isPhoneWidth()) toggleSidebar(true);
  }, [pathname, toggleSidebar]);

  // crossing the breakpoint: closed on the narrow side, the stored choice on the wide one
  const wasPhone = useRef(isPhone);
  useEffect(() => {
    if (wasPhone.current === isPhone) return;
    wasPhone.current = isPhone;
    toggleSidebar(isPhone || localStorage.getItem("app_sidebar_collapsed") === "true");
  }, [isPhone, toggleSidebar]);

  useEffect(() => {
    if (!isOpenOverPage) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) toggleSidebar(true);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpenOverPage, toggleSidebar]);

  return (
    <>
      {isOpenOverPage && (
        <button
          type="button"
          tabIndex={-1}
          aria-label={t("aria_labels.projects_sidebar.collapse_sidebar")}
          className="absolute inset-0 z-20 bg-backdrop"
          onClick={() => toggleSidebar(true)}
        />
      )}
      <ResizableSidebar
        // at phone width it lies over the page
        className={cn("max-md:absolute max-md:z-30 max-md:bg-canvas", !sidebarCollapsed && "max-md:shadow-e3")}
        showPeek={sidebarPeek}
        defaultWidth={storedValue ?? SIDEBAR_WIDTH}
        width={sidebarWidth}
        setWidth={setSidebarWidth}
        defaultCollapsed={sidebarCollapsed}
        peekDuration={1500}
        onWidthChange={handleWidthChange}
        onCollapsedChange={toggleSidebar}
        isCollapsed={sidebarCollapsed}
        toggleCollapsed={toggleSidebar}
        togglePeek={toggleSidebarPeek}
        extendedSidebar={
          <>
            <ExtendedAppSidebar />
          </>
        }
        isAnyExtendedSidebarExpanded={isAnyExtendedSidebarOpen}
        isAnySidebarDropdownOpen={isAnySidebarDropdownOpen}
      >
        <AppSidebar />
      </ResizableSidebar>
    </>
  );
});
