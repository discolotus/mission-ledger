import { FormEvent, useState } from "react";
import { Send } from "lucide-react";
import type { MissionControlPayload } from "../types";
import { StatusBadge } from "../components/StatusBadge";

interface ChatPageProps {
  payload: MissionControlPayload;
  sending: boolean;
  onSend(message: string): Promise<void>;
}

export function ChatPage({ payload, sending, onSend }: ChatPageProps) {
  const [draft, setDraft] = useState("");

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const message = draft.trim();
    if (!message) return;
    await onSend(message);
    setDraft("");
  }

  return (
    <div className="chat-layout">
      <section className="chat-transcript">
        <header className="pane-title">Operator Guidance Log</header>
        <div className="message-list">
          {payload.chat.messages.map((message, index) => (
            <article className="chat-message" key={`${message.timestamp}-${index}`}>
              <div>
                <strong>{message.role}</strong>
                <span>{message.timestamp || message.kind}</span>
              </div>
              <p>{message.content}</p>
            </article>
          ))}
          {!payload.chat.messages.length ? (
            <p className="empty-line">No chat messages have been captured yet.</p>
          ) : null}
        </div>
        <form className="chat-compose" onSubmit={handleSubmit}>
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Operator guidance"
            disabled={!payload.capabilities.canAppendChat || sending}
          />
          <button type="submit" className="primary-icon-button" disabled={!draft.trim() || sending}>
            <Send size={16} />
            Send
          </button>
        </form>
      </section>
      <aside className="chat-context">
        <header className="pane-title">Mission Context</header>
        <dl className="field-grid">
          <div>
            <dt>Mission</dt>
            <dd>{payload.mission.title}</dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>
              <StatusBadge status={payload.mission.status} />
            </dd>
          </div>
          <div>
            <dt>Active task</dt>
            <dd>{payload.chat.context.activeTaskId || "-"}</dd>
          </div>
          <div>
            <dt>Active run</dt>
            <dd>{payload.chat.context.activeRunId || "-"}</dd>
          </div>
        </dl>
        <section className="subsection">
          <h3>Next</h3>
          <p>{payload.chat.context.nextAction}</p>
        </section>
        <section className="subsection">
          <h3>Blockers</h3>
          {payload.chat.context.blockers.length ? (
            <div className="issue-list">
              {payload.chat.context.blockers.map((issue) => (
                <div className="inline-row" key={issue.issue_id}>
                  <StatusBadge status={issue.severity} label={issue.status} />
                  <strong>{issue.issue_id}</strong>
                  <span>{issue.title}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="empty-line">No active blockers.</p>
          )}
        </section>
      </aside>
    </div>
  );
}
