import { invoke } from "@tauri-apps/api/core";
import type {
  MissionControlClient,
  MissionControlLaunchConfig,
  MissionDiscoveryPayload,
  MissionRootDiscovery,
  MissionControlPayload,
} from "../types";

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

interface RawMissionDiscoveryPayload {
  roots?: RawMissionRoot[];
  skipped?: { root: string; reason: string }[];
  truncated?: boolean;
  scanRoots?: string[];
}

interface RawMissionRoot {
  root: string;
  projectName?: string;
  projectPath?: string;
  missionCount?: number;
  missions?: RawMissionSummary[];
}

interface RawMissionSummary {
  mission_id: string;
  title?: string;
  status?: string;
  goal?: string;
  current_milestone_id?: string | null;
  milestone_count?: number;
  feature_count?: number;
  blocking_issue_count?: number;
  markdown?: string;
  path?: string;
  updated_at?: string | null;
}

function normalizeDiscovery(payload: RawMissionDiscoveryPayload): MissionDiscoveryPayload {
  return {
    roots: (payload.roots || []).map(normalizeRoot),
    skipped: payload.skipped || [],
    truncated: Boolean(payload.truncated),
    scanRoots: payload.scanRoots || [],
  };
}

function normalizeRoot(root: RawMissionRoot): MissionRootDiscovery {
  const projectPath = root.projectPath || parentPath(root.root);
  const projectName = root.projectName || pathBaseName(projectPath);
  return {
    root: root.root,
    projectName,
    projectPath,
    missionCount: root.missionCount ?? root.missions?.length ?? 0,
    missions: (root.missions || []).map((mission) => ({
      missionId: mission.mission_id,
      title: missionTitle(mission),
      status: mission.status || "unknown",
      blockerCount: mission.blocking_issue_count || 0,
      milestoneCount: mission.milestone_count || 0,
      featureCount: mission.feature_count || 0,
      updatedAt: mission.updated_at || null,
      path: mission.path || `${root.root}/${mission.mission_id}`,
      root: root.root,
      projectName,
      projectPath,
    })),
  };
}

function missionTitle(mission: RawMissionSummary) {
  const title = (mission.title || mission.goal || "").trim();
  if (!title) return mission.mission_id;
  return title.length > 88 ? `${title.slice(0, 85)}...` : title;
}

function parentPath(path: string) {
  const normalized = path.replace(/\/+$/, "");
  const index = normalized.lastIndexOf("/");
  return index > 0 ? normalized.slice(0, index) : normalized || path;
}

function pathBaseName(path: string) {
  const normalized = path.replace(/\/+$/, "");
  const index = normalized.lastIndexOf("/");
  return index >= 0 ? normalized.slice(index + 1) : normalized;
}
