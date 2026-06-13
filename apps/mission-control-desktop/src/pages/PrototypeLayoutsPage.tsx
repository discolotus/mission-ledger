import type { MissionControlPayload, MissionTask, PageId, RunRecord } from "../types";
import { StatusBadge } from "../components/StatusBadge";

interface PrototypeLayoutsPageProps {
  payload: MissionControlPayload;
  layout: PageId;
}

export function PrototypeLayoutsPage({ payload, layout }: PrototypeLayoutsPageProps) {
  if (layout === "command-center") return <CommandCenter payload={payload} />;
  if (layout === "active-run-focus") return <ActiveRunFocus payload={payload} />;
  if (layout === "evidence-review") return <EvidenceReview payload={payload} />;
  if (layout === "mobile-triage") return <MobileTriage payload={payload} />;
  if (layout === "timeline-ledger") return <TimelineLedger payload={payload} />;
  if (layout === "issue-board") return <IssueBoard payload={payload} />;
  return <OperatorInbox payload={payload} />;
}

function CommandCenter({ payload }: { payload: MissionControlPayload }) {
  const activeTask = payload.overview.activeFeature.task || payload.tasks[0] || null;
  const activeRun = payload.overview.worker.run || payload.runs[0] || null;
  return (
    <div className="prototype-grid command-center-layout">
      <section className="prototype-rail">
        <PrototypeHeader label="Queue" title="Feature Tasks" />
        <TaskQueue tasks={payload.tasks} activeTaskId={activeTask?.feature_task_id || null} />
      </section>
      <section className="prototype-main">
        <PrototypeHeader label="Now" title="Worker Activity" />
        <RunStream run={activeRun} payload={payload} />
      </section>
      <section className="prototype-rail">
        <PrototypeHeader label="Inspect" title={activeTask?.feature_task_id || "No task"} />
        {activeTask ? <TaskInspector task={activeTask} /> : <p className="empty-line">No task.</p>}
      </section>
    </div>
  );
}

function ActiveRunFocus({ payload }: { payload: MissionControlPayload }) {
  const run = payload.overview.worker.run || payload.runs[0] || null;
  return (
    <div className="run-focus-layout">
      <section className="prototype-main run-focus-stream">
        <PrototypeHeader label="Run Focus" title={run?.run_id || "No active run"} />
        <RunStream run={run} payload={payload} large />
      </section>
      <aside className="prototype-rail">
        <PrototypeHeader label="Side Rail" title="Remaining Work" />
        <TaskQueue tasks={payload.tasks} activeTaskId={run?.feature_task_id || null} compact />
        <div className="prototype-divider" />
        <BlockerList payload={payload} />
      </aside>
    </div>
  );
}

function EvidenceReview({ payload }: { payload: MissionControlPayload }) {
  const selectedAssertion = payload.validation[0] || null;
  const imageRecord = payload.structuredRecords.find((record) => record.kind === "image");
  return (
    <div className="evidence-review-layout">
      <aside className="prototype-rail">
        <PrototypeHeader label="Assertions" title="Validation" />
        <div className="prototype-list">
          {payload.validation.map((assertion) => (
            <div className="prototype-row selected" key={assertion.id}>
              <StatusBadge status={assertion.status} />
              <strong>{assertion.id}</strong>
              <span>{assertion.statement}</span>
            </div>
          ))}
        </div>
      </aside>
      <section className="prototype-main">
        <PrototypeHeader label="Evidence" title={selectedAssertion?.statement || "No assertion"} />
        <div className="evidence-grid">
          {(selectedAssertion?.evidence || []).map((item) => (
            <div className="evidence-tile" key={item}>
              <StatusBadge status="available" />
              <strong>{item}</strong>
              <span>{evidenceKind(item)}</span>
            </div>
          ))}
          {payload.artifacts.behavior.map((artifact, index) => (
            <div className="evidence-tile" key={`behavior-${index}`}>
              <StatusBadge status={String(artifact.capture_status || "captured")} />
              <strong>{String(artifact.label || artifact.artifact_id || "artifact")}</strong>
              <span>{String(artifact.kind || "artifact")}</span>
            </div>
          ))}
        </div>
      </section>
      <aside className="prototype-rail preview-rail">
        <PrototypeHeader label="Preview" title={imageRecord?.title || "Artifact"} />
        <pre className="preview-block">{imageRecord?.content || "No preview selected."}</pre>
      </aside>
    </div>
  );
}

function MobileTriage({ payload }: { payload: MissionControlPayload }) {
  const run = payload.overview.worker.run || payload.runs[0] || null;
  const task = payload.overview.activeFeature.task || payload.tasks[0] || null;
  return (
    <div className="mobile-triage-shell">
      <div className="phone-frame">
        <PrototypeHeader label={payload.mission.id} title={payload.mission.displayStatus} />
        <TriageMetric label="Next" value={payload.mission.nextAction} />
        <TriageMetric label="Blockers" value={String(payload.summary.blockers)} tone="bad" />
        <TriageMetric label="Latest run" value={run ? `${run.run_id} ${run.status}` : "-"} />
        <TriageMetric label="Active task" value={task ? `${task.feature_task_id} ${task.title}` : "-"} />
        <section className="triage-section">
          <h3>Recent Evidence</h3>
          {(payload.validation[0]?.evidence || []).map((item) => (
            <div className="triage-row" key={item}>
              <StatusBadge status="available" />
              <span>{item}</span>
            </div>
          ))}
        </section>
        <section className="triage-section">
          <h3>Chat</h3>
          <p>{latestChatMessage(payload) || "No messages."}</p>
        </section>
      </div>
    </div>
  );
}

function TimelineLedger({ payload }: { payload: MissionControlPayload }) {
  const events = [
    ...payload.tasks.map((task) => ({
      id: task.feature_task_id,
      status: task.status,
      label: "Task",
      title: task.title,
      detail: task.scope,
    })),
    ...payload.runs.map((run) => ({
      id: run.run_id,
      status: run.status,
      label: "Run",
      title: run.issue_title,
      detail: `${run.agent || "-"} ${run.run_role || "-"}`,
    })),
    ...payload.validation.map((assertion) => ({
      id: assertion.id,
      status: assertion.status,
      label: "Validation",
      title: assertion.statement,
      detail: assertion.evidence.join(", ") || "-",
    })),
    ...payload.chat.context.blockers.map((issue) => ({
      id: issue.issue_id,
      status: issue.status,
      label: "Blocker",
      title: issue.title,
      detail: issue.description,
    })),
  ];
  return (
    <div className="timeline-ledger-layout">
      <PrototypeHeader label="Ledger" title="Mission Timeline" />
      <div className="timeline-list">
        {events.map((event) => (
          <article className="timeline-item" key={`${event.label}-${event.id}`}>
            <div className="timeline-marker" />
            <div>
              <span>{event.label}</span>
              <h2>{event.id}</h2>
            </div>
            <StatusBadge status={event.status} />
            <p>{event.title}</p>
            <em>{event.detail}</em>
          </article>
        ))}
      </div>
    </div>
  );
}

function IssueBoard({ payload }: { payload: MissionControlPayload }) {
  const columns = [
    { id: "planned", label: "Planned" },
    { id: "running", label: "Running" },
    { id: "needs_repair", label: "Needs repair" },
    { id: "validating", label: "Validating" },
    { id: "passed", label: "Passed" },
    { id: "blocked", label: "Blocked" },
  ];
  return (
    <div className="issue-board-layout">
      {columns.map((column) => {
        const tasks = tasksForColumn(payload, column.id);
        return (
          <section className="board-column" key={column.id}>
            <PrototypeHeader label={String(tasks.length)} title={column.label} />
            {tasks.map((task) => (
              <article className="board-card" key={task.feature_task_id}>
                <div>
                  <strong>{task.feature_task_id}</strong>
                  <StatusBadge status={task.status} />
                </div>
                <p>{task.title}</p>
                <span>{task.milestone_id}</span>
              </article>
            ))}
          </section>
        );
      })}
    </div>
  );
}

function OperatorInbox({ payload }: { payload: MissionControlPayload }) {
  const items = [
    ...payload.chat.context.blockers.map((issue) => ({
      id: issue.issue_id,
      status: issue.severity,
      label: "Blocker",
      title: issue.title,
      detail: issue.description,
    })),
    ...payload.validation
      .filter((assertion) => assertion.status !== "pass")
      .map((assertion) => ({
        id: assertion.id,
        status: assertion.status,
        label: "Assertion",
        title: assertion.statement,
        detail: assertion.evidence.join(", ") || "Evidence pending",
      })),
    ...payload.runs
      .filter((run) => run.status !== "pass")
      .map((run) => ({
        id: run.run_id,
        status: run.status,
        label: "Run",
        title: run.issue_title,
        detail: run.run_dir,
      })),
  ];
  return (
    <div className="operator-inbox-layout">
      <section className="prototype-main">
        <PrototypeHeader label={String(items.length)} title="Operator Inbox" />
        <div className="inbox-list">
          {(items.length ? items : emptyInboxItems(payload)).map((item) => (
            <article className="inbox-item" key={`${item.label}-${item.id}`}>
              <StatusBadge status={item.status} />
              <span>{item.label}</span>
              <strong>{item.id}</strong>
              <p>{item.title}</p>
              <em>{item.detail}</em>
            </article>
          ))}
        </div>
      </section>
      <aside className="prototype-rail">
        <PrototypeHeader label="Context" title="Next Action" />
        <p className="large-callout">{payload.mission.nextAction}</p>
        <div className="prototype-divider" />
        <TriageMetric label="Open blockers" value={String(payload.summary.blockers)} tone="bad" />
        <TriageMetric
          label="Task progress"
          value={`${payload.summary.passedTasks}/${payload.summary.totalTasks}`}
        />
      </aside>
    </div>
  );
}

function PrototypeHeader({ label, title }: { label: string; title: string }) {
  return (
    <header className="prototype-heading">
      <span>{label}</span>
      <h2>{title}</h2>
    </header>
  );
}

function TaskQueue({
  tasks,
  activeTaskId,
  compact = false,
}: {
  tasks: MissionTask[];
  activeTaskId: string | null;
  compact?: boolean;
}) {
  return (
    <div className={`prototype-list ${compact ? "compact" : ""}`}>
      {tasks.map((task) => (
        <div
          className={`prototype-row ${task.feature_task_id === activeTaskId ? "selected" : ""}`}
          key={task.feature_task_id}
        >
          <StatusBadge status={task.status} />
          <strong>{task.feature_task_id}</strong>
          <span>{task.title}</span>
        </div>
      ))}
    </div>
  );
}

function RunStream({
  run,
  payload,
  large = false,
}: {
  run: RunRecord | null;
  payload: MissionControlPayload;
  large?: boolean;
}) {
  return (
    <div className={`run-stream ${large ? "large" : ""}`}>
      {run ? (
        <div className="run-stream-summary">
          <StatusBadge status={run.status} />
          <strong>{run.run_id}</strong>
          <span>{run.issue_title}</span>
          <em>{run.agent || "-"} / {run.run_role || "-"}</em>
        </div>
      ) : (
        <p className="empty-line">No worker run recorded.</p>
      )}
      <section className="subsection">
        <h3>Commands</h3>
        <ul className="mono-list">
          {(payload.overview.worker.toolCalls.length
            ? payload.overview.worker.toolCalls
            : ["waiting for command telemetry"]
          ).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </section>
      <section className="subsection">
        <h3>Log tail</h3>
        <ul className="log-list">
          {payload.overview.worker.logTail.map((line, index) => (
            <li key={`${line.file}-${index}`}>
              <span>{line.file}</span>
              {line.line}
            </li>
          ))}
        </ul>
      </section>
      <section className="subsection">
        <h3>Changed files / evidence</h3>
        <div className="prototype-list compact">
          {payload.structuredRecords.slice(0, 4).map((record) => (
            <div className="prototype-row" key={record.id}>
              <StatusBadge status={record.kind === "image" ? "captured" : "available"} />
              <strong>{record.kind}</strong>
              <span>{record.title}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function TaskInspector({ task }: { task: MissionTask }) {
  return (
    <div className="task-inspector">
      <StatusBadge status={task.status} />
      <h3>{task.title}</h3>
      <p>{task.scope}</p>
      <dl className="field-grid">
        <div>
          <dt>Milestone</dt>
          <dd>{task.milestone_id}</dd>
        </div>
        <div>
          <dt>Runs</dt>
          <dd>{task.latest_run_refs.join(", ") || "-"}</dd>
        </div>
      </dl>
      <div className="prototype-list compact">
        {task.assertions.map((assertion) => (
          <div className="prototype-row" key={assertion.id}>
            <StatusBadge status={assertion.status} />
            <strong>{assertion.id}</strong>
            <span>{assertion.statement}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function BlockerList({ payload }: { payload: MissionControlPayload }) {
  return (
    <div className="prototype-list compact">
      {payload.chat.context.blockers.map((issue) => (
        <div className="prototype-row" key={issue.issue_id}>
          <StatusBadge status={issue.severity} label={issue.status} />
          <strong>{issue.issue_id}</strong>
          <span>{issue.title}</span>
        </div>
      ))}
      {!payload.chat.context.blockers.length ? <p className="empty-line">No blockers.</p> : null}
    </div>
  );
}

function TriageMetric({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "bad";
}) {
  return (
    <div className={`triage-metric ${tone === "bad" ? "urgent" : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function evidenceKind(value: string) {
  if (value.includes(".png")) return "screenshot";
  if (value.includes(".log")) return "log";
  return "artifact";
}

function latestChatMessage(payload: MissionControlPayload) {
  const messages = payload.chat.messages;
  return messages.length ? messages[messages.length - 1].content : "";
}

function tasksForColumn(payload: MissionControlPayload, column: string) {
  if (column === "blocked") {
    const blockedTaskIds = new Set(
      payload.chat.context.blockers
        .map((issue) => issue.feature_task_id)
        .filter((id): id is string => Boolean(id)),
    );
    return payload.tasks.filter((task) => blockedTaskIds.has(task.feature_task_id));
  }
  if (column === "needs_repair") {
    return payload.tasks.filter((task) => task.status === "needs_repair" || task.repair_task_ids.length);
  }
  return payload.tasks.filter((task) => task.status === column);
}

function emptyInboxItems(payload: MissionControlPayload) {
  return [
    {
      id: payload.mission.id,
      status: payload.mission.displayStatus,
      label: "Mission",
      title: "No intervention items",
      detail: payload.mission.nextAction,
    },
  ];
}
