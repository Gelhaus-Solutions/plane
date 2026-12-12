/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { createServer } from "node:http";
import type { RequestListener } from "node:http";
import type { AddressInfo } from "node:net";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { DashboardsService } from "@/services/dashboards.service";
import { DashboardRoot } from "./dashboard-root";

type TRequest = { data?: unknown; error?: unknown };

// what the two requests of a dashboard came back with, and where the API listens
const state = vi.hoisted(() => ({ api: "", dashboard: {} as TRequest, numbers: {} as TRequest }));

vi.mock("@plane/constants", () => ({
  get API_BASE_URL() {
    return state.api;
  },
}));
vi.mock("@plane/services", () => ({ normalizeAPIRequestURL: (url: string) => url }));
vi.mock("@plane/i18n", () => ({ useTranslation: () => ({ t: (key: string) => key, currentLocale: "en" }) }));
vi.mock("@plane/utils", () => ({
  cn: (...classes: unknown[]) => classes.filter(Boolean).join(" "),
  copyTextToClipboard: vi.fn(),
}));
vi.mock("@plane/blocks/common", () => ({ FavoriteStar: () => null }));
vi.mock("@plane/blocks/dialog", () => ({ ConfirmDialog: () => null }));
vi.mock("@plane/blocks/project-badge", () => ({ ProjectBadge: () => null }));
vi.mock("@plane/blocks/toast", () => ({ setToast: vi.fn() }));
vi.mock("@/components/analytics/charts/cards", () => ({ Segmented: () => null }));
vi.mock("@/components/power-k/core/shortcut-handler", () => ({ isTypingInInput: () => false }));
vi.mock("@/components/sidebar/sidebar-toggle-button", () => ({ AppSidebarToggleButton: () => null }));
vi.mock("@/hooks/store/use-app-theme", () => ({ useAppTheme: () => ({ sidebarCollapsed: false }) }));
vi.mock("@/hooks/store/use-member", () => ({ useMember: () => ({ getUserDetails: () => undefined }) }));
vi.mock("@/hooks/store/use-project", () => ({
  useProject: () => ({ joinedProjectIds: [], getProjectById: () => undefined }),
}));
vi.mock("@/hooks/store/use-workspace", () => ({ useWorkspace: () => ({ currentWorkspace: undefined }) }));
vi.mock("@/hooks/store/user", () => ({ useUser: () => ({ data: undefined }) }));
vi.mock("./presence", () => ({ DashboardPresence: () => null }));
vi.mock("./widget-editor", () => ({ WidgetEditor: () => null }));
vi.mock("./widget-body", () => ({ WidgetBody: ({ data }: { data: { value: number } }) => <b>{data.value}</b> }));
vi.mock("./use-dashboards", () => ({
  PERIODS: [],
  countsProject: () => true,
  dashboardsService: {},
  refreshDashboards: vi.fn(),
  useDashboard: () => ({ ...state.dashboard, mutate: vi.fn() }),
  useDashboardData: () => ({ ...state.numbers, mutate: vi.fn() }),
  useDashboardScope: () => ({
    scope: {},
    effective: { period: "quarter", project_ids: [], pql: "" },
    update: vi.fn(),
    reset: vi.fn(),
    tried: false,
  }),
}));

const DASHBOARD = {
  id: "d1",
  name: "Delivery",
  description: "",
  owner_id: "u1",
  access: "private",
  can_edit: false,
  is_favorite: false,
  project_ids: [],
  widgets: [{ id: "w1", title: "Resolved", chart: "number", pql: "", config: {}, width: 3, height: 3, sort_order: 1 }],
};
const NUMBERS = { period: { bucket: "week" }, widgets: { w1: { value: 4711 } } };

let answer: RequestListener;
const api = createServer((request, response) => answer(request, response));

const networkFailure: RequestListener = (request) => request.socket.destroy();
const status =
  (code: number, body: object): RequestListener =>
  (_, response) => {
    response.writeHead(code, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body));
  };

/** What the service rejects with when the API answers like this: what SWR hands the page as its error */
const failure = async (listener: RequestListener) => {
  answer = listener;
  const request = new DashboardsService().retrieve("ws", "d1");
  return request.then(
    () => expect.unreachable("the request should have failed"),
    (error: unknown) => error
  );
};

const serverError = () => failure(status(500, { error: "Something went wrong please try again later" }));

const page = () =>
  renderToStaticMarkup(
    <MemoryRouter>
      <DashboardRoot workspaceSlug="ws" dashboardId="d1" />
    </MemoryRouter>
  );

beforeAll(async () => {
  await new Promise<void>((resolve) => api.listen(0, "127.0.0.1", resolve));
  state.api = `http://127.0.0.1:${(api.address() as AddressInfo).port}`;
});
afterAll(() => {
  api.close();
});
beforeEach(() => {
  state.dashboard = { data: DASHBOARD };
  state.numbers = {};
});

describe("a network failure", () => {
  it("shows an error with a retry instead of the loading animation", async () => {
    expect(page()).toContain("animate-pulse");

    state.numbers = { error: await failure(networkFailure) };
    const html = page();
    expect(html).toContain("dashboards.errors.data");
    expect(html).toContain("common.retry");
    expect(html).not.toContain("animate-pulse");
  });

  it("says so when the dashboard itself could not be loaded", async () => {
    state.dashboard = { error: await failure(networkFailure) };
    const html = page();
    expect(html).toContain("dashboards.errors.load");
    expect(html).toContain("common.retry");
    expect(html).not.toContain("animate-pulse");
  });
});

describe("a server error", () => {
  it("offers a retry and is not reported as not found", async () => {
    state.dashboard = { error: await serverError() };
    const html = page();
    expect(html).toContain("dashboards.errors.load");
    expect(html).toContain("common.retry");
    expect(html).not.toContain("dashboards.not_found");
  });

  it("leaves not found to a dashboard that is gone", async () => {
    state.dashboard = { error: await failure(status(404, { error: "Dashboard not found" })) };
    expect(page()).toContain("dashboards.not_found");
  });
});

describe("a failed reload", () => {
  it("drops the earlier numbers and says so", async () => {
    state.numbers = { data: NUMBERS };
    expect(page()).toContain("4711");

    // SWR keeps the previous period's data beside the new period's error
    state.numbers = { data: NUMBERS, error: await serverError() };
    const html = page();
    expect(html).not.toContain("4711");
    expect(html).toContain("dashboards.errors.data");
  });
});
