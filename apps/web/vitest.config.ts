/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { defineConfig } from "vitest/config";

// apart from vite.config.ts, whose React Router plugin builds the app
export default defineConfig({
  resolve: { alias: { "@": import.meta.dirname } },
  test: { environment: "node", include: ["**/*.test.{ts,tsx}"], exclude: ["**/node_modules/**", "build/**"] },
});
