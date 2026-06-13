import { invoke } from "@tauri-apps/api/core";
import type {
  MissionControlClient,
  MissionControlLaunchConfig,
  MissionControlPayload,
} from "../types";
import { normalizeDiscovery, type RawMissionDiscoveryPayload } from "./discoveryNormalize";

interface TauriLoadArgs {
  missionRoot: string;
  missionId: string;
  runsDb?: string;
  runLimit: number;
}

export const tauriClient: MissionControlClient = {
  sourceLabel: "tauri",

  async discoverMissions() {
    const payload = await invoke<RawMissionDiscoveryPayload>("discover_missions");
    return normalizeDiscovery(payload);
  },

  async loadSnapshot(config: MissionControlLaunchConfig) {
    return invoke<MissionControlPayload>("load_snapshot", { args: toTauriArgs(config) });
  },

  async appendChat(config: MissionControlLaunchConfig, message: string) {
    return invoke<MissionControlPayload>("append_chat", {
      args: {
        ...toTauriArgs(config),
        message,
      },
    });
  },

  async renameMission(config: MissionControlLaunchConfig, title: string) {
    return invoke<MissionControlPayload>("rename_mission", {
      args: {
        ...toTauriArgs(config),
        title,
      },
    });
  },
};

function toTauriArgs(config: MissionControlLaunchConfig): TauriLoadArgs {
  return {
    missionRoot: config.missionRoot,
    missionId: config.missionId,
    runsDb: config.runsDb || undefined,
    runLimit: config.runLimit,
  };
}
