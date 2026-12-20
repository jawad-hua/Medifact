import { expect, test } from "@playwright/test";
import { coverage } from "../scripts/routes.js";

test("every discovered route appears in at least one demo scene", () => {
  const missing = coverage().filter((r) => !r.scenes.length && !r.exempt).map((r) => r.route);
  expect(missing).toEqual([]);
});
