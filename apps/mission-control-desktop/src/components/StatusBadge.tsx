import { statusTone } from "../status";

interface StatusBadgeProps {
  status: string;
  label?: string;
}

export function StatusBadge({ status, label }: StatusBadgeProps) {
  return (
    <span className={`status-badge tone-${statusTone(status)}`}>
      {label || status}
    </span>
  );
}
