import test from "node:test";
import assert from "node:assert/strict";

import {
  isProductRouteAllowed,
  navigationFor,
  parseProductFeatures,
} from "../lib/product-surface";

test("InterviewPilot navigation exposes exactly the Stage B surfaces", () => {
  const nav = navigationFor("interviewpilot", parseProductFeatures());
  assert.deepEqual(
    nav.primary.map((item) => item.label),
    [
      "Dashboard",
      "Interview Coach",
      "Mock Interview",
      "Resume & Target Job",
      "Knowledge Base",
      "Learning Progress",
      "Interview History",
      "Settings",
    ],
  );
  assert.equal(nav.secondary.length, 0);
});

test("InterviewPilot route policy hides DeepTutor compatibility surfaces", () => {
  const features = parseProductFeatures();
  for (const path of ["/home", "/co-writer", "/book", "/playground", "/memory/l3", "/space/learning", "/partners"]) {
    assert.equal(isProductRouteAllowed(path, "interviewpilot", features), false, path);
  }
  for (const path of ["/dashboard", "/materials", "/interview/new", "/interview/abc/result", "/knowledge", "/settings/appearance"]) {
    assert.equal(isProductRouteAllowed(path, "interviewpilot", features), true, path);
  }
  assert.equal(isProductRouteAllowed("/settings/tools", "interviewpilot", features), false);
});

test("DeepTutor compatibility mode keeps legacy routes accessible", () => {
  assert.equal(isProductRouteAllowed("/co-writer", "deeptutor"), true);
  assert.equal(navigationFor("deeptutor").primary.some((item) => item.href === "/book"), true);
});

test("feature overrides filter navigation and routes from one source", () => {
  const features = parseProductFeatures('{"mockInterview":false}');
  assert.equal(navigationFor("interviewpilot", features).primary.some((item) => item.key === "mock-interview"), false);
  assert.equal(isProductRouteAllowed("/interview/new", "interviewpilot", features), false);
});
