import { spawn } from "node:child_process";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, type PluginOption } from "vite";

// Dev-only: expose the real `ml mission-control-discover` scanner at /__missions/discover
// so the browser build (which otherwise uses the static fixture) reflects local missions.
// No effect on the Tauri/production build.
//
// By default it runs the repo's CLI via `uv run ml` from the repo root, so it always uses
// this checkout's code (the global `ml` on PATH may be a stale install lacking these
// subcommands). Override the whole invocation with MISSION_CONTROL_HELPER if needed.
function missionDiscoveryDevPlugin(): PluginOption {
  return {
    name: "mission-discovery-dev",
    apply: "serve",
    configureServer(server) {
      const repoRoot = resolve(server.config.root, "../..");
      server.middlewares.use("/__missions/discover", (_req, res) => {
        const override = process.env.MISSION_CONTROL_HELPER;
        const [command, baseArgs] = override
          ? [override, []]
          : ["uv", ["run", "ml"]];
        const args = [...baseArgs, "mission-control-discover"];
        const scanRoot = process.env.MISSION_CONTROL_SCAN_ROOT;
        if (scanRoot) {
          args.push("--scan-root", scanRoot);
        }

        const child = spawn(command, args, { cwd: repoRoot, env: process.env });
        let stdout = "";
        let stderr = "";
        child.stdout.on("data", (chunk) => (stdout += chunk));
        child.stderr.on("data", (chunk) => (stderr += chunk));
        child.on("error", (error) => {
          res.statusCode = 500;
          res.setHeader("content-type", "application/json");
          res.end(JSON.stringify({ error: `failed to launch ${command}: ${error.message}` }));
        });
        child.on("close", (code) => {
          res.setHeader("content-type", "application/json");
          if (code !== 0) {
            res.statusCode = 500;
            res.end(JSON.stringify({ error: stderr.trim() || `${command} exited with ${code}` }));
            return;
          }
          res.statusCode = 200;
          res.end(stdout || JSON.stringify({ roots: [] }));
        });
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), missionDiscoveryDevPlugin()],
  clearScreen: false,
  server: {
    port: 5173,
    strictPort: true,
    watch: {
      ignored: ["**/src-tauri/target/**", "**/src-tauri/gen/**"],
    },
  },
});
