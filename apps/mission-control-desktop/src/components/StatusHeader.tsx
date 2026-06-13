import { useEffect, useMemo, useState } from "react";
import { Check, Pencil, RefreshCcw, Search, X } from "lucide-react";
import type { MissionChoice, MissionControlLaunchConfig, MissionControlPayload } from "../types";
import { StatusBadge } from "./StatusBadge";

interface StatusHeaderProps {
  payload: MissionControlPayload;
  launchConfig: MissionControlLaunchConfig;
  missionChoices: MissionChoice[];
  discovering: boolean;
  discoveryError: string | null;
  loading: boolean;
  error: string | null;
  onConfigChange(config: MissionControlLaunchConfig): void;
  onDiscoverMissions(): void;
  onRenameMission(title: string): Promise<void>;
  onRefresh(): void;
}

export function StatusHeader({
  payload,
  launchConfig,
  missionChoices,
  discovering,
  discoveryError,
  loading,
  error,
  onConfigChange,
  onDiscoverMissions,
  onRenameMission,
  onRefresh,
}: StatusHeaderProps) {
  const taskTotal = Math.max(1, payload.summary.totalTasks);
  const taskPercent = Math.round((payload.summary.passedTasks / taskTotal) * 100);
  const selectedMissionKey = missionKey(launchConfig.missionRoot, launchConfig.missionId);
  const selectedMission = useMemo(
    () =>
      missionChoices.find(
        (item) => missionKey(item.root, item.missionId) === selectedMissionKey,
      ),
    [missionChoices, selectedMissionKey],
  );
  const projectName = selectedMission?.projectName || projectNameFromRoot(launchConfig.missionRoot);
  const projectPath = selectedMission?.projectPath || projectPathFromRoot(launchConfig.missionRoot);
  const [isRenaming, setIsRenaming] = useState(false);
  const [draftTitle, setDraftTitle] = useState(payload.mission.title);
  const [renameError, setRenameError] = useState<string | null>(null);

  useEffect(() => {
    if (!isRenaming) setDraftTitle(payload.mission.title);
  }, [isRenaming, payload.mission.title]);

  async function saveTitle() {
    const nextTitle = draftTitle.trim();
    if (!nextTitle) {
      setRenameError("Mission name cannot be empty.");
      return;
    }
    try {
      await onRenameMission(nextTitle);
      setRenameError(null);
      setIsRenaming(false);
    } catch (renameFailure) {
      setRenameError(
        renameFailure instanceof Error ? renameFailure.message : String(renameFailure),
      );
    }
  }

  return (
    <header className="status-header">
      <div className="mission-line">
        <div>
          <div className="mission-kicker">MISSION CONTROL / {projectName}</div>
          {isRenaming ? (
            <div className="rename-row">
              <input
                value={draftTitle}
                autoFocus
                onChange={(event) => setDraftTitle(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    void saveTitle();
                  }
                  if (event.key === "Escape") {
                    setDraftTitle(payload.mission.title);
                    setRenameError(null);
                    setIsRenaming(false);
                  }
                }}
              />
              <button className="icon-button" type="button" onClick={() => void saveTitle()}>
                <Check size={16} aria-hidden="true" />
                <span className="sr-only">Save mission name</span>
              </button>
              <button
                className="icon-button"
                type="button"
                onClick={() => {
                  setDraftTitle(payload.mission.title);
                  setRenameError(null);
                  setIsRenaming(false);
                }}
              >
                <X size={16} aria-hidden="true" />
                <span className="sr-only">Cancel rename</span>
              </button>
            </div>
          ) : (
            <div className="title-row">
              <h1>{payload.mission.title}</h1>
              <button
                className="icon-button"
                type="button"
                onClick={() => setIsRenaming(true)}
              >
                <Pencil size={15} aria-hidden="true" />
                <span className="sr-only">Rename mission</span>
              </button>
            </div>
          )}
          {renameError ? <div className="inline-error">{renameError}</div> : null}
        </div>
        <div className="mission-state">
          <StatusBadge status={payload.mission.displayStatus} />
          <button className="icon-button" type="button" onClick={onRefresh} disabled={loading}>
            <RefreshCcw size={16} aria-hidden="true" />
            <span className="sr-only">Refresh</span>
          </button>
        </div>
      </div>

      <div className="mission-picker-row">
        <label className="mission-picker">
          Mission
          <select
            value={selectedMissionKey}
            onChange={(event) => {
              const choice = missionChoices.find(
                (item) => missionKey(item.root, item.missionId) === event.target.value,
              );
              if (!choice) return;
              onConfigChange({
                ...launchConfig,
                missionRoot: choice.root,
                missionId: choice.missionId,
              });
            }}
          >
            {missionChoices.length ? (
              missionChoices.map((choice) => (
                <option key={missionKey(choice.root, choice.missionId)} value={missionKey(choice.root, choice.missionId)}>
                  {choice.title} / {choice.status} / {choice.projectName}
                </option>
              ))
            ) : (
              <option value={selectedMissionKey}>
                {payload.mission.title} / {projectName}
              </option>
            )}
          </select>
        </label>
        <div className="mission-picker-meta">
          {missionChoices.length ? (
            <span>
              {missionChoices.length} mission{missionChoices.length === 1 ? "" : "s"} discovered
            </span>
          ) : (
            <span>No discovered missions yet</span>
          )}
          {discoveryError ? <strong>{discoveryError}</strong> : null}
        </div>
        <button
          className="scan-button"
          type="button"
          onClick={onDiscoverMissions}
          disabled={discovering}
        >
          <Search size={15} aria-hidden="true" />
          <span>{discovering ? "Scanning" : "Scan"}</span>
        </button>
      </div>

      <div className="summary-grid">
        <SummaryMetric
          label="Milestones"
          value={`${payload.summary.passedMilestones}/${payload.summary.totalMilestones}`}
        />
        <SummaryMetric
          label="Tasks"
          value={`${payload.summary.passedTasks}/${payload.summary.totalTasks}`}
        />
        <SummaryMetric label="Blockers" value={String(payload.summary.blockers)} />
        <SummaryMetric label="Runs" value={String(payload.summary.runs)} />
        <SummaryMetric label="Artifacts" value={String(payload.summary.artifacts)} />
        <div className="progress-cell">
          <span>{taskPercent}% tasks passed</span>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${taskPercent}%` }} />
          </div>
        </div>
      </div>

      <div className="project-row">
        <div className="project-field">
          <span>Project</span>
          <strong>{projectName}</strong>
        </div>
        <div className="project-field wide">
          <span>Folder</span>
          <strong title={projectPath}>{projectPath}</strong>
        </div>
        <div className="project-field">
          <span>Mission Folder</span>
          <strong>{payload.mission.id}</strong>
        </div>
        {error ? <div className="error-pill">{error}</div> : null}
      </div>
    </header>
  );
}

function missionKey(root: string, missionId: string) {
  return `${root}::${missionId}`;
}

function projectNameFromRoot(root: string) {
  return pathBaseName(projectPathFromRoot(root)) || "Project";
}

function projectPathFromRoot(root: string) {
  const normalized = root.replace(/\/+$/, "");
  if (!normalized || normalized === "_missions") return ".";
  const index = normalized.lastIndexOf("/");
  return index > 0 ? normalized.slice(0, index) : ".";
}

function pathBaseName(path: string) {
  const normalized = path.replace(/\/+$/, "");
  const index = normalized.lastIndexOf("/");
  return index >= 0 ? normalized.slice(index + 1) : normalized;
}

function SummaryMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="summary-metric">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
