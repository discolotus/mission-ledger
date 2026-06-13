import { AlertTriangle, CheckCircle2 } from "lucide-react";
import type { RelatedTarget } from "../recordLinks";
import type { TriageCategory, TriageItem } from "../triage";
import { StatusBadge } from "./StatusBadge";

interface TriageBandProps {
  items: TriageItem[];
  onNavigate(target: RelatedTarget): void;
}

const CATEGORY_LABEL: Record<TriageCategory, string> = {
  blocker: "Blocker",
  assertion: "Assertion",
  run: "Run",
};

export function TriageBand({ items, onNavigate }: TriageBandProps) {
  return (
    <section className="triage-band" aria-label="Needs attention">
      <div className="triage-header">
        <AlertTriangle size={16} />
        <h2>Needs Attention</h2>
        <span className="triage-count">{items.length}</span>
      </div>
      {items.length ? (
        <ul className="triage-list">
          {items.map((item) => {
            const target = item.target;
            const content = (
              <>
                <span className="triage-kicker">{CATEGORY_LABEL[item.category]}</span>
                <StatusBadge status={item.tone} label={item.badgeLabel} />
                <strong className="triage-ref">{item.refId}</strong>
                <span className="triage-title">{item.title}</span>
                {item.detail ? <span className="triage-detail">{item.detail}</span> : null}
              </>
            );
            return (
              <li key={item.key}>
                {target ? (
                  <button
                    className="triage-item is-clickable"
                    type="button"
                    onClick={() => onNavigate(target)}
                  >
                    {content}
                  </button>
                ) : (
                  <div className="triage-item">{content}</div>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="triage-clear">
          <CheckCircle2 size={16} />
          <span>All clear — no blockers, unmet assertions, or stalled runs.</span>
        </div>
      )}
    </section>
  );
}
