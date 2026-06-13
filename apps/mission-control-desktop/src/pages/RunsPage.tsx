import type { MissionControlPayload } from "../types";
import type { RelatedResolver, RelatedTarget } from "../recordLinks";
import { RecordInspector } from "../components/RecordInspector";
import { StatusBadge } from "../components/StatusBadge";

interface RunsPageProps {
  payload: MissionControlPayload;
  selectedRecordId: string | null;
  expandedRecordIds: Set<string>;
  onSelectRecord(recordId: string): void;
  onToggleRecord(recordId: string): void;
  resolveRelated: RelatedResolver;
  onNavigateRelated(target: RelatedTarget): void;
}

export function RunsPage({
  payload,
  selectedRecordId,
  expandedRecordIds,
  onSelectRecord,
  onToggleRecord,
  resolveRelated,
  onNavigateRelated,
}: RunsPageProps) {
  return (
    <div className="page-stack two-column-page">
      <div className="primary-list">
        {payload.runs.map((run) => (
          <section className="data-section" key={run.run_id}>
            <div className="section-heading">
              <div>
                <span>{run.run_id}</span>
                <h2>{run.issue_title}</h2>
              </div>
              <StatusBadge status={run.status} />
            </div>
            <dl className="field-grid">
              <div>
                <dt>Agent</dt>
                <dd>{run.agent || "-"}</dd>
              </div>
              <div>
                <dt>Role</dt>
                <dd>{run.run_role || "-"}</dd>
              </div>
              <div>
                <dt>Mission refs</dt>
                <dd>
                  {run.milestone_id || "-"} / {run.feature_task_id || "-"}
                </dd>
              </div>
              <div>
                <dt>Validation</dt>
                <dd>{run.validator_status || "-"}</dd>
              </div>
              <div>
                <dt>Behavior</dt>
                <dd>{run.behavior_status || "-"}</dd>
              </div>
              <div>
                <dt>Changed files</dt>
                <dd>{run.changed_file_count}</dd>
              </div>
            </dl>
            <section className="subsection">
              <h3>Logs</h3>
              <div className="log-preview-grid">
                {Object.entries(run.logs).map(([filename, log]) => (
                  <div key={filename} className="log-preview">
                    <strong>{filename}</strong>
                    <span>{log.preview}</span>
                  </div>
                ))}
              </div>
            </section>
          </section>
        ))}
      </div>
      <aside className="inspector-column">
        <h2>Run Files</h2>
        <RecordInspector
          records={payload.recordsByPage.runs || []}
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
