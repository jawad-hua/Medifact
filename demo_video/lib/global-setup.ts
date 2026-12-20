import fs from "node:fs";
import path from "node:path";
import { OUT } from "./common.js";

/** Clear the JSON-lines result logs once per run (specs append one line per test). */
export default function globalSetup() {
  const logs = ["a11y-moderate.jsonl", "a11y-serious.jsonl", "layout-small-targets.jsonl", "layout-overflow.jsonl"];
  const only = process.env.KEEP_LOGS ? [] : logs;
  for (const f of only) fs.rmSync(path.join(OUT, f), { force: true });
}
