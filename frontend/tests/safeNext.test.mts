import assert from "node:assert/strict";
import test from "node:test";

import { safeNext } from "../src/lib/safeNext.ts";

test("keeps in-app paths, including query strings", () => {
  assert.equal(safeNext("/documents"), "/documents");
  assert.equal(safeNext("/documents/abc123?tab=audit"), "/documents/abc123?tab=audit");
  assert.equal(safeNext("/price-book"), "/price-book");
});

test("falls back to the dashboard when there is nothing usable", () => {
  for (const v of [null, undefined, "", "documents", "login"]) assert.equal(safeNext(v as string | null | undefined), "/");
});

test("refuses anything that could leave the site", () => {
  for (const v of [
    "https://evil.example",
    "http://evil.example/login",
    "//evil.example",
    "///evil.example",
    "/\\evil.example",
    "javascript:alert(1)",
    "/\t/evil.example", // browsers drop the tab and read //evil.example
    "/\n/evil.example",
    "\\\\evil.example",
  ]) {
    assert.equal(safeNext(v), "/", JSON.stringify(v));
  }
});

test("never bounces back to the sign-in screens", () => {
  for (const v of ["/login", "/login?next=/documents", "/signup", "/signup?next=/x"]) assert.equal(safeNext(v), "/", v);
  assert.equal(safeNext("/login-help"), "/login-help"); // a different page that merely starts with the same letters
});
