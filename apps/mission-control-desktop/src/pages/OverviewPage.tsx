import { useMemo } from "react";
import type { MissionControlPayload, MissionTask } from "../types";
import type { RelatedResolver, RelatedTarget } from "../recordLinks";
import { buildTriage } from "../triage";
import { Panel } from "../components/Panel";
import { StatusBadge } from "../components/StatusBadge";
import { TriageBand } from "../components/TriageBand";

interface OverviewPageProps {
  payload: MissionControlPayload;
  selectedFeatureId: string | null;
  activePaneIndex: number;
  onSelectFeature(featureId: string): void;
  resolveRelated: RelatedResolver;
  onNavigateRelated(target: RelatedTarget): void;
}

export function OverviewPage({
  payload,
  selectedFeatureId,
  activePaneIndex,
  onSelectFeature,
  resolveRelated,
  onNavigateRelated,
}: OverviewPageProps) {
  const selectedTask = payload.tasks.find((task) => task.feature_task_id === selectedFeatureId);
  const activeTask = selectedTask || payload.overview.activeFeature.task;
  const triageItems = useMemo(
    () => buildTriage(payload, resolveRelated),
    [payload, resolveRelated],
  );

  return (
    <div className="overview-page">
      <TriageBand items={triageItems} onNavigate={onNavigateRelated} />
      <div className="overview-grid">
      <Panel title={payload.overview.worker.title} active={activePaneIndex === 0}>
        <WorkerActivity payload={payload} />
      </Panel>
      <Panel
        title={`${selectedTask ? "Selected Feature" : "Active Feature"} ${
          activeTask?.feature_task_id || "-"
        }`}
        active={activePaneIndex === 1}
      >
        <ActiveFeature task={activeTask} nextAction={payload.mission.nextAction} />
      </Panel>
      <Panel title={`Features (${payload.overview.features.length})`} active={activePaneIndex === 2}>
        <div className="feature-list">
          {payload.overview.features.map((feature) => (
            <button
              key={feature.id}
              className={`feature-row ${
                (selectedFeatureId || payload.overview.activeFeature.id) === feature.id
                  ? "selected"
                  : ""
              }`}
              type="button"
              onClick={() => onSelectFeature(feature.id)}
            >
              <span>{feature.isActive ? "active" : "queued"}</span>
              <strong>{feature.id}</strong>
              <StatusBadge status={feature.status} />
              <em>{feature.title}</em>
            </button>
          ))}
        </div>
      </Panel>
      <Panel title="Progress Log" active={activePaneIndex === 3}>
        <div className="progress-events">
          {payload.overview.progress.map((event) => (
            <div key={event.id} className="progress-event">
              <StatusBadge status={event.severity || event.status} label={event.status} />
              <strong>{event.id}</strong>
              <span>{event.label}</span>
              <p>{event.title}</p>
            </div>
          ))}
          {!payload.overview.progress.length ? (
            <p className="empty-line">No progress events recorded.</p>
          ) : null}
        </div>
      </Panel>
      </div>
    </div>
  );
}

function WorkerActivity({ payload }: { payload: MissionControlPayload }) {
  const worker = payload.overview.worker;
  return (
    <div className="stack">
      {worker.messages.map((message) => (
        <p key={message} className="muted-line">
          {message}
        </p>
      ))}
      {worker.run ? (
        <dl className="field-grid">
          <div>
            <dt>Issue</dt>
            <dd>
              {worker.run.issue_id} {worker.run.issue_title}
            </dd>
          </div>
          <div>
            <dt>Agent</dt>
            <dd>{worker.run.agent || "-"}</dd>
          </div>
          <div>
            <dt>Role</dt>
            <dd>{worker.run.run_role || "-"}</dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>
              <StatusBadge status={worker.run.status} />
            </dd>
          </div>
        </dl>
      ) : null}
      <section className="subsection">
        <h3>Tool calls / commands</h3>
        {worker.toolCalls.length ? (
          <ul className="mono-list">
            {worker.toolCalls.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : (
          <p className="empty-line">None recorded yet.</p>
        )}
      </section>
      <section className="subsection">
        <h3>Live log tail</h3>
        {worker.logTail.length ? (
          <ul className="log-list">
            {worker.logTail.map((line, index) => (
              <li key={`${line.file}-${index}`}>
                <span>{line.file}</span>
                {line.line}
              </li>
            ))}
          </ul>
        ) : (
          <p className="empty-line">Waiting for worker log output.</p>
        )}
      </section>
    </div>
  );
}

function ActiveFeature({
  task,
  nextAction,
}: {
  task: MissionTask | null;
  nextAction: string;
}) {
  if (!task) {
    return (
      <div className="stack">
        <p>No active feature.</p>
        <p className="muted-line">{nextAction}</p>
      </div>
    );
  }

  return (
    <div className="stack">
      <dl className="field-grid">
        <div>
          <dt>Task</dt>
          <dd>{task.title}</dd>
        </div>
        <div>
          <dt>Status</dt>
          <dd>
            <StatusBadge status={task.status} />
          </dd>
        </div>
        <div>
          <dt>Milestone</dt>
          <dd>{task.milestone_id}</dd>
        </div>
        <div>
          <dt>Runs</dt>
          <dd>{task.latest_run_refs.join(", ") || "-"}</dd>
        </div>
      </dl>
      <section className="subsection">
        <h3>Description</h3>
        <p>{task.scope || "-"}</p>
      </section>
      <section className="subsection">
        <h3>Validation Assertions</h3>
        {task.assertions.length ? (
          <ul className="assertion-list">
            {task.assertions.map((assertion) => (
              <li key={assertion.id}>
                <StatusBadge status={assertion.status} />
                <strong>{assertion.id}</strong>
                <span>{assertion.method}</span>
                <p>{assertion.statement}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="empty-line">No validation contracts linked.</p>
        )}
      </section>
      <section className="subsection">
        <h3>Next</h3>
        <p>{nextAction}</p>
      </section>
    </div>
  );
}
