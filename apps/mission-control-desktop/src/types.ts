export type PageId =
  | "overview"
  | "milestones"
  | "tasks"
  | "validation"
  | "runs"
  | "artifacts"
  | "chat"
  | "command-center"
  | "active-run-focus"
  | "evidence-review"
  | "mobile-triage"
  | "timeline-ledger"
  | "issue-board"
  | "operator-inbox";

export type StatusTone = "good" | "active" | "pending" | "bad" | "muted";

export interface PageDefinition {
  id: PageId;
  label: string;
}

export interface FieldPair {
  key: string;
  value: string;
}

export interface StructuredRecord {
  id: string;
  title: string;
  kind: string;
  ownerType: string;
  ownerId: string;
  ownerLabel: string;
  group: string;
  relatedIds: string[];
  path: string | null;
  fields: FieldPair[];
  content: string;
  previewDataUrl?: string;
}

export interface MissionSummary {
  passedMilestones: number;
  totalMilestones: number;
  passedTasks: number;
  totalTasks: number;
  blockers: number;
  runs: number;
  runCounts: Record<string, number>;
  artifacts: number;
}

export interface MissionMeta {
  id: string;
  title: string;
  status: string;
  displayStatus: string;
  goal: string;
  nextAction: string;
  root: string;
}

export interface MissionTask {
  feature_task_id: string;
  milestone_id: string;
  title: string;
  scope: string;
  status: string;
  validation_assertion_ids: string[];
  latest_run_refs: string[];
  repair_task_ids: string[];
  dependencies: string[];
  assertions: ValidationAssertion[];
  discoveredIssues: DiscoveredIssue[];
}

export interface ValidationAssertion {
  id: string;
  statement: string;
  source: string;
  method: string;
  status: string;
  required: boolean;
  evidence: string[];
  applicable_feature_task_ids: string[];
}

export interface DiscoveredIssue {
  issue_id: string;
  title: string;
  description: string;
  severity: string;
  status: string;
  blocking: boolean;
  milestone_id: string | null;
  feature_task_id: string | null;
  run_id: string | null;
  evidence_refs: string[];
}

export interface Milestone {
  milestone_id: string;
  title: string;
  objective: string;
  status: string;
  feature_task_ids: string[];
  validation_assertion_ids: string[];
  run_refs: string[];
}

export interface RunLogPreview {
  preview: string;
  tail: string[];
}

export interface RunRecord {
  run_id: string;
  status: string;
  run_role: string | null;
  agent: string;
  issue_id: string;
  issue_title: string;
  milestone_id: string | null;
  feature_task_id: string | null;
  validator_status: string;
  behavior_status: string;
  changed_file_count: number;
  evidence_path: string;
  run_dir: string;
  logs: Record<string, RunLogPreview>;
}

export interface WorkerLogLine {
  file: string;
  line: string;
}

export interface WorkerPanel {
  title: string;
  run: RunRecord | null;
  toolCalls: string[];
  logTail: WorkerLogLine[];
  messages: string[];
}

export interface FeatureSummary {
  id: string;
  milestoneId: string;
  title: string;
  status: string;
  isActive: boolean;
}

export interface FeaturePanel {
  id: string | null;
  title: string;
  task: MissionTask | null;
  assertions: ValidationAssertion[];
  nextAction: string;
}

export interface ProgressEvent {
  id: string;
  kind: "run" | "blocker";
  status: string;
  label: string;
  title: string;
  severity?: string;
}

export interface ChatMessage {
  role: string;
  content: string;
  timestamp: string;
  kind: string;
}

export interface MissionControlPayload {
  schemaVersion: number;
  mission: MissionMeta;
  summary: MissionSummary;
  pages: PageDefinition[];
  overview: {
    worker: WorkerPanel;
    activeFeature: FeaturePanel;
    features: FeatureSummary[];
    progress: ProgressEvent[];
  };
  milestones: Milestone[];
  tasks: MissionTask[];
  validation: ValidationAssertion[];
  runs: RunRecord[];
  artifacts: {
    behavior: Record<string, unknown>[];
    files: Record<string, unknown>[];
    records: StructuredRecord[];
  };
  chat: {
    messages: ChatMessage[];
    context: {
      activeTaskId: string | null;
      activeRunId: string | null;
      nextAction: string;
      blockers: DiscoveredIssue[];
    };
  };
  structuredRecords: StructuredRecord[];
  recordsByPage: Partial<Record<PageId, StructuredRecord[]>>;
  capabilities: {
    canStartMission: boolean;
    canChatReply: boolean;
    canAppendChat: boolean;
    canRevealFile: boolean;
    canOpenWorkspace: boolean;
  };
}

export interface MissionControlLaunchConfig {
  missionRoot: string;
  missionId: string;
  runsDb?: string;
  runLimit: number;
}

export interface MissionChoice {
  missionId: string;
  title: string;
  status: string;
  blockerCount: number;
  milestoneCount: number;
  featureCount: number;
  updatedAt: string | null;
  path: string;
  root: string;
  projectName: string;
  projectPath: string;
}

export interface MissionRootDiscovery {
  root: string;
  projectName: string;
  projectPath: string;
  missionCount: number;
  missions: MissionChoice[];
}

export interface MissionDiscoveryPayload {
  roots: MissionRootDiscovery[];
  skipped: { root: string; reason: string }[];
  truncated: boolean;
  scanRoots: string[];
}

export interface MissionControlClient {
  sourceLabel: string;
  discoverMissions(): Promise<MissionDiscoveryPayload>;
  loadSnapshot(config: MissionControlLaunchConfig): Promise<MissionControlPayload>;
  appendChat(
    config: MissionControlLaunchConfig,
    message: string,
  ): Promise<MissionControlPayload>;
  renameMission(
    config: MissionControlLaunchConfig,
    title: string,
  ): Promise<MissionControlPayload>;
}
