// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import { strings } from "./strings";

/** Raw contents of every component source file (excluding tests/generated). */
const modules = import.meta.glob("/src/**/*.tsx", {
  query: "?raw",
  import: "default",
  eager: true,
});
const componentSources = (Object.entries(modules) as Array<[string, string]>).filter(
  ([path]) =>
    !path.includes(".test.tsx") &&
    !path.includes("/generated/") &&
    !path.includes("/test/"),
);

/** All leaf string values in the catalog (English v1). */
function catalogValues(): Set<string> {
  const values = new Set<string>();
  const walk = (node: unknown): void => {
    if (typeof node === "string") {
      values.add(node);
    } else if (node && typeof node === "object") {
      for (const value of Object.values(node)) {
        walk(value);
      }
    }
  };
  walk(strings);
  return values;
}

const JSX_TEXT = /(?<!=)>([A-Za-z][^<>{};"'`=$()[\];\n]*[A-Za-z])</g;
const ATTR_TEXT = /\b(?:aria-label|placeholder|title|alt)="([^"]+)"/g;

describe("string catalog (AC-B03-13)", () => {
  it("contains every user-facing string used in components", () => {
    const catalog = catalogValues();
    const violations: string[] = [];

    for (const [path, source] of componentSources) {
      for (const match of source.matchAll(JSX_TEXT)) {
        const text = match[1].replace(/\s+/g, " ").trim();
        if (/[A-Za-z]/.test(text) && !catalog.has(text)) {
          violations.push(`${path}: ${JSON.stringify(text)}`);
        }
      }
      for (const match of source.matchAll(ATTR_TEXT)) {
        const text = match[1].trim();
        if (/[A-Za-z]/.test(text) && !catalog.has(text)) {
          violations.push(`${path}: ${JSON.stringify(text)}`);
        }
      }
    }

    expect(violations).toEqual([]);
  });

  it("covers the core screens", () => {
    expect(strings.signIn.title).toBe("Sign in");
    expect(strings.users.title).toBe("Users & invitations");
    expect(strings.errors.serverErrorTitle).toBe("Something went wrong");
  });
});
