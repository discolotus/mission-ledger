import type { MissionControlPayload } from "../types";
import { StatusBadge } from "../components/StatusBadge";

export function MilestonesPage({ payload }: { payload: MissionControlPayload }) {
  return (
    <div className="page-stack">
      <section className="data-section">
        <div className="section-heading">
          <div>
            <span>Mission structure</span>
            <h2>Milestones</h2>
          </div>
          <span className="section-count">{payload.milestones.length}</span>
        </div>
        {payload.milestones.length ? (
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Milestone</th>
                <th>Status</th>
                <th>Tasks</th>
                <th>Assertions</th>
                <th>Runs</th>
              </tr>
            </thead>
            <tbody>
              {payload.milestones.map((milestone) => (
                <tr key={milestone.milestone_id}>
                  <td>
                    <div className="ledger-primary">
                      <span className="ledger-id">{milestone.milestone_id}</span>
                      <strong>{milestone.title}</strong>
                    </div>
                    {milestone.objective ? (
                      <p className="ledger-sub">{milestone.objective}</p>
                    ) : null}
                  </td>
                  <td>
                    <StatusBadge status={milestone.status} />
                  </td>
                  <td className="ledger-refs">{milestone.feature_task_ids.join(", ") || "-"}</td>
                  <td className="ledger-refs">
                    {milestone.validation_assertion_ids.join(", ") || "-"}
                  </td>
                  <td className="ledger-refs">{milestone.run_refs.join(", ") || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="empty-line">No milestones recorded.</p>
        )}
      </section>
    </div>
  );
}
