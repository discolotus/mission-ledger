import type { MissionControlPayload } from "../types";
import type { RelatedResolver, RelatedTarget } from "../recordLinks";
import { RecordInspector } from "../components/RecordInspector";
import { StatusBadge } from "../components/StatusBadge";

interface ValidationPageProps {
  payload: MissionControlPayload;
  selectedRecordId: string | null;
  expandedRecordIds: Set<string>;
  onSelectRecord(recordId: string): void;
  onToggleRecord(recordId: string): void;
  resolveRelated: RelatedResolver;
  onNavigateRelated(target: RelatedTarget): void;
}

export function ValidationPage({
  payload,
  selectedRecordId,
  expandedRecordIds,
  onSelectRecord,
  onToggleRecord,
  resolveRelated,
  onNavigateRelated,
}: ValidationPageProps) {
  return (
    <div className="page-stack two-column-page">
      <div className="primary-list">
        {payload.validation.map((assertion) => (
          <section className="data-section" key={assertion.id}>
            <div className="section-heading">
              <div>
                <span>{assertion.id}</span>
                <h2>{assertion.method}</h2>
              </div>
              <StatusBadge status={assertion.status} />
            </div>
            <p>{assertion.statement}</p>
            <dl className="field-grid">
              <div>
                <dt>Source</dt>
                <dd>{assertion.source}</dd>
              </div>
              <div>
                <dt>Required</dt>
                <dd>{assertion.required ? "yes" : "no"}</dd>
              </div>
              <div>
                <dt>Feature tasks</dt>
                <dd>{assertion.applicable_feature_task_ids.join(", ") || "-"}</dd>
              </div>
              <div>
                <dt>Evidence</dt>
                <dd>{assertion.evidence.join(", ") || "-"}</dd>
              </div>
            </dl>
          </section>
        ))}
      </div>
      <aside className="inspector-column">
        <h2>Validator Records</h2>
        <RecordInspector
          records={payload.recordsByPage.validation || []}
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
