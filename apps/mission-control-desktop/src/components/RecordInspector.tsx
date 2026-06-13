import { ChevronDown, ChevronRight } from "lucide-react";
import type { StructuredRecord } from "../types";
import type { RelatedResolver, RelatedTarget } from "../recordLinks";

interface RecordInspectorProps {
  records: StructuredRecord[];
  selectedRecordId: string | null;
  expandedRecordIds: Set<string>;
  onSelect(recordId: string): void;
  onToggle(recordId: string): void;
  resolveRelated?: RelatedResolver;
  onNavigateRelated?(target: RelatedTarget): void;
}

export function RecordInspector({
  records,
  selectedRecordId,
  expandedRecordIds,
  onSelect,
  onToggle,
  resolveRelated,
  onNavigateRelated,
}: RecordInspectorProps) {
  if (!records.length) {
    return <p className="empty-line">No structured records.</p>;
  }

  let currentGroup = "";
  return (
    <div className="record-list">
      {records.map((record) => {
        const isExpanded = expandedRecordIds.has(record.id);
        const groupChanged = record.group !== currentGroup;
        currentGroup = record.group;
        return (
          <div key={record.id}>
            {groupChanged ? <div className="record-group">{record.group}</div> : null}
            <article
              className={`record-row ${selectedRecordId === record.id ? "selected" : ""}`}
              onClick={() => onSelect(record.id)}
            >
              <button
                className="disclosure-button"
                type="button"
                onClick={(event) => {
                  event.stopPropagation();
                  onToggle(record.id);
                }}
              >
                {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                <span className="sr-only">{isExpanded ? "Collapse" : "Expand"}</span>
              </button>
              <div className="record-main">
                <div className="record-title">
                  {record.previewDataUrl ? (
                    <button
                      type="button"
                      className="record-thumb-button"
                      aria-label={isExpanded ? "Collapse preview" : "Expand preview"}
                      onClick={(event) => {
                        event.stopPropagation();
                        onToggle(record.id);
                      }}
                    >
                      <img
                        className="record-thumb"
                        src={record.previewDataUrl}
                        alt={`${record.title} preview`}
                      />
                    </button>
                  ) : null}
                  <span>{record.ownerLabel}</span>
                  <strong>{record.title}</strong>
                  <em>{record.kind}</em>
                </div>
                <div className="record-meta">
                  <span>related=</span>
                  {record.relatedIds.length
                    ? record.relatedIds.map((token, index) => {
                        const target = resolveRelated?.(token) ?? null;
                        const separator = index < record.relatedIds.length - 1 ? ", " : "";
                        if (target && onNavigateRelated) {
                          return (
                            <span key={token}>
                              <button
                                type="button"
                                className="related-link"
                                onClick={(event) => {
                                  event.stopPropagation();
                                  onNavigateRelated(target);
                                }}
                              >
                                {token}
                              </button>
                              {separator}
                            </span>
                          );
                        }
                        return (
                          <span key={token}>
                            {token}
                            {separator}
                          </span>
                        );
                      })
                    : "-"}
                  {record.path ? ` | file=${fileName(record.path)}` : ""}
                </div>
                {record.fields.length ? (
                  <dl className="field-grid compact">
                    {record.fields.slice(0, isExpanded ? 12 : 3).map((field) => (
                      <div key={`${record.id}-${field.key}`}>
                        <dt>{field.key}</dt>
                        <dd>{field.value}</dd>
                      </div>
                    ))}
                  </dl>
                ) : null}
                {isExpanded ? (
                  record.previewDataUrl ? (
                    <figure className="image-preview">
                      <img src={record.previewDataUrl} alt={`${record.title} preview`} />
                    </figure>
                  ) : (
                    <pre className="record-content">
                      {record.content || "No preview content."}
                    </pre>
                  )
                ) : null}
              </div>
            </article>
          </div>
        );
      })}
    </div>
  );
}

function fileName(path: string) {
  const parts = path.split("/");
  return parts[parts.length - 1] || path;
}
