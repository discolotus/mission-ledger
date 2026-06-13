import type { MissionControlPayload } from "../types";
import type { RelatedResolver, RelatedTarget } from "../recordLinks";
import { RecordInspector } from "../components/RecordInspector";
import { StatusBadge } from "../components/StatusBadge";

interface TasksPageProps {
  payload: MissionControlPayload;
  selectedRecordId: string | null;
  expandedRecordIds: Set<string>;
  onSelectRecord(recordId: string): void;
  onToggleRecord(recordId: string): void;
  resolveRelated: RelatedResolver;
  onNavigateRelated(target: RelatedTarget): void;
}

export function TasksPage({
  payload,
  selectedRecordId,
  expandedRecordIds,
  onSelectRecord,
  onToggleRecord,
  resolveRelated,
  onNavigateRelated,
}: TasksPageProps) {
  return (
    <div className="page-stack two-column-page">
      <div className="primary-list">
        {payload.tasks.map((task) => (
          <section className="data-section" key={task.feature_task_id}>
            <div className="section-heading">
              <div>
                <span>{task.feature_task_id}</span>
                <h2>{task.title}</h2>
              </div>
              <StatusBadge status={task.status} />
            </div>
            <p>{task.scope || "-"}</p>
            <dl className="field-grid compact">
              <div>
                <dt>Milestone</dt>
                <dd>{task.milestone_id}</dd>
              </div>
              <div>
                <dt>Dependencies</dt>
                <dd>{task.dependencies.join(", ") || "none declared"}</dd>
              </div>
              <div>
                <dt>Runs</dt>
                <dd>{task.latest_run_refs.join(", ") || "-"}</dd>
              </div>
              <div>
                <dt>Repairs</dt>
                <dd>{task.repair_task_ids.join(", ") || "-"}</dd>
              </div>
            </dl>
            <div className="inline-list">
              {task.assertions.map((assertion) => (
                <div key={assertion.id} className="inline-row">
                  <StatusBadge status={assertion.status} />
                  <strong>{assertion.id}</strong>
                  <span>{assertion.statement}</span>
                </div>
              ))}
            </div>
            {task.discoveredIssues.length ? (
              <div className="issue-list">
                {task.discoveredIssues.map((issue) => (
                  <div key={issue.issue_id} className="inline-row">
                    <StatusBadge status={issue.severity} label={issue.status} />
                    <strong>{issue.issue_id}</strong>
                    <span>{issue.title}</span>
                  </div>
                ))}
              </div>
            ) : null}
          </section>
        ))}
      </div>
      <aside className="inspector-column">
        <h2>Structured Data</h2>
        <RecordInspector
          records={payload.recordsByPage.tasks || []}
          selectedRecordId={selectedRecordId}
          expandedRecordIds={expandedRecordIds}
          onSelect={onSelectRecord}
          onToggle={onToggleRecord}
          resolveRelated={resolveRelated}
          onNavigateRelated={onNavigateRelated}
        />
      </aside>
    </div>
  );
}
