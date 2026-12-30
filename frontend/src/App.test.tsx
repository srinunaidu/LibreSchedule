// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import { router } from "./router";

type RouteLike = { path?: string; children?: RouteLike[] };

function collectPaths(routes: RouteLike[]): Set<string> {
  const paths = new Set<string>();
  const walk = (list: RouteLike[]): void => {
    for (const route of list) {
      if (route.path !== undefined) {
        paths.add(route.path);
      }
      if (route.children) {
        walk(route.children);
      }
    }
  };
  walk(routes);
  return paths;
}

describe("router", () => {
  it("registers the B03 routes", () => {
    const paths = collectPaths(router.routes as unknown as RouteLike[]);
    for (const path of [
      "/signin",
      "/forgot-password",
      "/accept-invite",
      "/accept-reset",
      "/change-password",
      "/dashboard",
      "/my-schedule",
      "/users",
      "/users/new",
      "/users/:userId",
      "/403",
      "/404",
      "/500",
    ]) {
      expect(paths.has(path)).toBe(true);
    }
  });
});
