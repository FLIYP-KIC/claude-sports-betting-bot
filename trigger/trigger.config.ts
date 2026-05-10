import { defineConfig } from "@trigger.dev/sdk";

export default defineConfig({
  project: "proj_buyuhinpznerrlsdetxs",
  maxDuration: 300,

  dirs: ["./src"],

  // No Python build extensions needed — all tasks are pure TypeScript.
  // Python pipeline (run_daily.py) continues to work locally on your Mac.
});
