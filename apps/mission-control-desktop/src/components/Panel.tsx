import type { ReactNode } from "react";

interface PanelProps {
  title: string;
  active?: boolean;
  children: ReactNode;
}

export function Panel({ title, active = false, children }: PanelProps) {
  return (
    <section className={`panel ${active ? "active" : ""}`}>
      <header className="panel-header">{title}</header>
      <div className="panel-body">{children}</div>
    </section>
  );
}
