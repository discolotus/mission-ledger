import { fixtureClient } from "./fixtureClient";
import { tauriClient } from "./tauriClient";
import type { MissionControlClient, MissionControlLaunchConfig } from "../types";

declare global {
  interface Window {
    __TAURI_INTERNALS__?: unknown;
  }
}

export function createMissionControlClient(): MissionControlClient {
  if (window.__TAURI_INTERNALS__) {
    return tauriClient;
  }
  return fixtureClient;
}

export function defaultLaunchConfig(): MissionControlLaunchConfig {
  const params = new URLSearchParams(window.location.search);
  return {
    missionRoot: params.get("missionRoot") || "_missions",
    missionId: params.get("missionId") || "mission-control-demo",
    runsDb: params.get("runsDb") || undefined,
    runLimit: Number(params.get("runLimit") || 50),
  };
}
