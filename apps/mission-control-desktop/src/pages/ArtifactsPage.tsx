import type { MissionControlPayload } from "../types";
import type { RelatedResolver, RelatedTarget } from "../recordLinks";
import { RecordInspector } from "../components/RecordInspector";
import { StatusBadge } from "../components/StatusBadge";

interface ArtifactsPageProps {
  payload: MissionControlPayload;
  selectedRecordId: string | null;
  expandedRecordIds: Set<string>;
  onSelectRecord(recordId: string): void;
  onToggleRecord(recordId: string): void;
  resolveRelated: RelatedResolver;
  onNavigateRelated(target: RelatedTarget): void;
}

export function ArtifactsPage({
  payload,
  selectedRecordId,
  expandedRecordIds,
  onSelectRecord,
  onToggleRecord,
  resolveRelated,
  onNavigateRelated,
}: ArtifactsPageProps) {
  return (
    <div className="page-stack two-column-page artifacts-page">
      <div className="primary-list">
        <section className="data-section">
          <div className="section-heading">
            <div>
              <span>Behavior QA</span>
              <h2>Artifacts</h2>
            </div>
          </div>
          <div className="artifact-list">
            {payload.artifacts.behavior.map((artifact, index) => (
              <ArtifactRow key={`${artifact.run_id}-${index}`} artifact={artifact} />
            ))}
            {!payload.artifacts.behavior.length ? (
              <p className="empty-line">No behavior artifacts.</p>
            ) : null}
          </div>
        </section>
        <section className="data-section">
          <div className="section-heading">
            <div>
              <span>Mission and runs</span>
              <h2>Files</h2>
            </div>
          </div>
          <div className="artifact-list">
            {payload.artifacts.files.map((artifact, index) => (
              <ArtifactRow key={`${artifact.scope}-${index}`} artifact={artifact} />
            ))}
            {!payload.artifacts.files.length ? <p className="empty-line">No artifact files.</p> : null}
          </div>
        </section>
      </div>
      <aside className="inspector-column">
        <h2>Structured Data Browser</h2>
        <RecordInspector
          records={payload.recordsByPage.artifacts || []}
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

function ArtifactRow({ artifact }: { artifact: Record<string, unknown> }) {
  const status = String(artifact.capture_status || artifact.status || artifact.type || "available");
  const label = String(artifact.label || artifact.artifact_id || artifact.path || "-");
  const scope = String(artifact.run_id || artifact.scope || "-");
  const path = String(artifact.canonical_path || artifact.preview_path || artifact.path || artifact.url || "-");

  return (
    <div className="artifact-row">
      <StatusBadge status={status} />
      <strong>{scope}</strong>
      <span>{label}</span>
      <em>{path}</em>
    </div>
  );
}
