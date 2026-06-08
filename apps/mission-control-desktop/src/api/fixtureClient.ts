import fixtureSnapshot from "../test-fixtures/mission-control-demo.snapshot.json";
import type {
  ChatMessage,
  MissionControlClient,
  MissionControlLaunchConfig,
  MissionDiscoveryPayload,
  MissionControlPayload,
} from "../types";
import { normalizeDiscovery, type RawMissionDiscoveryPayload } from "./discoveryNormalize";

// Dev-only endpoint served by the Vite middleware in vite.config.ts; runs the real
// `ml mission-control-discover` scanner so browser dev reflects local missions.
const DEV_DISCOVERY_ENDPOINT = "/__missions/discover";

async function fetchLiveDiscovery(): Promise<MissionDiscoveryPayload | null> {
  if (!import.meta.env.DEV) return null;
  try {
    const response = await fetch(DEV_DISCOVERY_ENDPOINT);
    if (!response.ok) return null;
    const raw = (await response.json()) as RawMissionDiscoveryPayload;
    if (!raw || !Array.isArray(raw.roots)) return null;
    return normalizeDiscovery(raw);
  } catch {
    return null;
  }
}

let fixtureState = structuredClone(fixtureSnapshot) as MissionControlPayload;
// Stand-in behavior screenshot for the demo mission so evidence thumbnails read as captured
// UI, not a flat color. The real backend supplies actual screenshot data URLs.
const demoPreviewSvg = [
  '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="200" viewBox="0 0 320 200">',
  '<rect width="320" height="200" fill="#0b1626"/>',
  '<rect width="320" height="28" fill="#22d3ee"/>',
  '<rect x="12" y="8" width="86" height="12" rx="3" fill="#04111f"/>',
  '<circle cx="300" cy="14" r="6" fill="#04111f"/>',
  '<rect x="12" y="46" width="170" height="16" rx="3" fill="#e2e8f0"/>',
  '<rect x="12" y="74" width="296" height="10" rx="3" fill="#33455c"/>',
  '<rect x="12" y="90" width="296" height="10" rx="3" fill="#33455c"/>',
  '<rect x="12" y="106" width="210" height="10" rx="3" fill="#33455c"/>',
  '<rect x="12" y="136" width="138" height="40" rx="6" fill="#16324b"/>',
  '<rect x="158" y="136" width="138" height="40" rx="6" fill="#16324b"/>',
  '<circle cx="286" cy="156" r="11" fill="#22c55e"/>',
  "</svg>",
].join("");
const demoPreviewDataUrl = `data:image/svg+xml,${encodeURIComponent(demoPreviewSvg)}`;
const fixtureMissions: MissionDiscoveryPayload = {
  roots: [
    {
      root: "_missions",
      projectName: "mission-ledger",
      projectPath: "/Users/tleo/code/mission-ledger",
      missionCount: 3,
      missions: [
        {
          missionId: "mission-control-demo",
          title: "Mission Control Demo",
          status: "running",
          blockerCount: 1,
          milestoneCount: 2,
          featureCount: 3,
          updatedAt: "2026-06-07T17:30:00Z",
          path: "_missions/mission-control-demo",
          root: "_missions",
          projectName: "mission-ledger",
          projectPath: "/Users/tleo/code/mission-ledger",
        },
        {
          missionId: "merge-queue-hardening",
          title: "Merge Queue Hardening",
          status: "planned",
          blockerCount: 0,
          milestoneCount: 4,
          featureCount: 9,
          updatedAt: "2026-06-07T15:10:00Z",
          path: "_missions/merge-queue-hardening",
          root: "_missions",
          projectName: "mission-ledger",
          projectPath: "/Users/tleo/code/mission-ledger",
        },
        {
          missionId: "evidence-publisher",
          title: "Evidence Publisher",
          status: "blocked",
          blockerCount: 2,
          milestoneCount: 3,
          featureCount: 6,
          updatedAt: "2026-06-06T22:44:00Z",
          path: "_missions/evidence-publisher",
          root: "_missions",
          projectName: "mission-ledger",
          projectPath: "/Users/tleo/code/mission-ledger",
        },
      ],
    },
  ],
  skipped: [],
  truncated: false,
  scanRoots: ["_missions"],
};

export const fixtureClient: MissionControlClient = {
  sourceLabel: "fixture",

  async discoverMissions() {
    const live = await fetchLiveDiscovery();
    if (live && live.roots.length) {
      return live;
    }
    return structuredClone(fixtureMissions);
  },

  async loadSnapshot(config: MissionControlLaunchConfig) {
    return payloadForConfig(config);
  },

  async appendChat(_config: MissionControlLaunchConfig, message: string) {
    const chatMessage: ChatMessage = {
      role: "operator",
      kind: "guidance",
      timestamp: new Date().toISOString(),
      content: message,
    };
    fixtureState = {
      ...fixtureState,
      chat: {
        ...fixtureState.chat,
        messages: [...fixtureState.chat.messages, chatMessage],
      },
    };
    return payloadForConfig(_config);
  },

  async renameMission(config: MissionControlLaunchConfig, title: string) {
    const nextTitle = title.trim();
    if (!nextTitle) throw new Error("Mission name cannot be empty.");
    fixtureMissions.roots = fixtureMissions.roots.map((root) => ({
      ...root,
      missions: root.missions.map((mission) =>
        mission.root === config.missionRoot && mission.missionId === config.missionId
          ? { ...mission, title: nextTitle }
          : mission,
      ),
    }));
    if (fixtureState.mission.id === config.missionId) {
      fixtureState = {
        ...fixtureState,
        mission: { ...fixtureState.mission, title: nextTitle },
      };
    }
    return payloadForConfig(config);
  },
};

function payloadForConfig(config: MissionControlLaunchConfig) {
  const payload = structuredClone(fixtureState);
  const choice = fixtureMissions.roots
    .flatMap((root) => root.missions)
    .find(
      (mission) => mission.root === config.missionRoot && mission.missionId === config.missionId,
    );
  if (!choice) return withImagePreviews(payload);
  payload.mission = {
    ...payload.mission,
    id: choice.missionId,
    title: choice.title,
    status: choice.status,
    displayStatus: choice.status,
    root: choice.root,
  };
  payload.summary = {
    ...payload.summary,
    blockers: choice.blockerCount,
    totalMilestones: choice.milestoneCount,
    totalTasks: choice.featureCount,
  };
  return withImagePreviews(payload);
}

function withImagePreviews(payload: MissionControlPayload) {
  const addPreview = (record: (typeof payload.structuredRecords)[number]) =>
    record.kind === "image" && !record.previewDataUrl
      ? { ...record, previewDataUrl: demoPreviewDataUrl }
      : record;
  const recordsByPage = Object.fromEntries(
    Object.entries(payload.recordsByPage).map(([page, records]) => [
      page,
      records?.map(addPreview),
    ]),
  );
  return {
    ...payload,
    structuredRecords: payload.structuredRecords.map(addPreview),
    artifacts: {
      ...payload.artifacts,
      records: payload.artifacts.records.map(addPreview),
    },
    recordsByPage,
  } as MissionControlPayload;
}
